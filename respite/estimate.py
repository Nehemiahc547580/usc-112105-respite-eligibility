"""断点回归估计：局部线性、稳健标准误、模糊断点的 Wald 比与跨范围合并。

只使用标准库。矩阵规模很小（每个范围 4 个回归量），直接求正规方程。
"""
import math

Z_95 = 1.959963984540054


def _solve(matrix, rhs):
    """高斯-约当消元解 matrix·x = rhs，matrix 为 n×n。"""
    n = len(matrix)
    aug = [list(matrix[i]) + [rhs[i]] for i in range(n)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(aug[r][col]))
        if abs(aug[pivot][col]) < 1e-12:
            raise ValueError("设计矩阵奇异，无法估计（样本可能过少）")
        aug[col], aug[pivot] = aug[pivot], aug[col]
        for row in range(n):
            if row != col and aug[row][col] != 0.0:
                factor = aug[row][col] / aug[col][col]
                for k in range(col, n + 1):
                    aug[row][k] -= factor * aug[col][k]
    return [aug[i][n] / aug[i][i] for i in range(n)]


def _matmul(a, b):
    return [
        [sum(a[i][k] * b[k][j] for k in range(len(b))) for j in range(len(b[0]))]
        for i in range(len(a))
    ]


def _xtwx(x_rows, weights):
    k = len(x_rows[0])
    out = [[0.0] * k for _ in range(k)]
    for row, w in zip(x_rows, weights):
        for i in range(k):
            for j in range(k):
                out[i][j] += w * row[i] * row[j]
    return out


def _inverse(matrix):
    n = len(matrix)
    cols = []
    for j in range(n):
        unit = [1.0 if i == j else 0.0 for i in range(n)]
        cols.append(_solve(matrix, unit))
    return [[cols[j][i] for j in range(n)] for i in range(n)]


def wls(x_rows, y, weights):
    """加权最小二乘。返回 (beta, residuals, (X'WX)^-1)。"""
    xtwx = _xtwx(x_rows, weights)
    xtwx_inv = _inverse(xtwx)
    xt_wy = [
        sum(w * row[i] * yi for row, w, yi in zip(x_rows, weights, y))
        for i in range(len(x_rows[0]))
    ]
    beta = [sum(xtwx_inv[i][j] * xt_wy[j] for j in range(len(xt_wy))) for i in range(len(xtwx_inv))]
    residuals = [
        yi - sum(b * x for b, x in zip(beta, row))
        for yi, row in zip(y, x_rows)
    ]
    return beta, residuals, xtwx_inv


def hc1_cross_cov(x_rows, weights, resid_a, resid_b, xtwx_inv):
    """两个同设计方程残差的 HC1 交叉协方差，用于 Wald 比的 delta 法。"""
    n, k = len(x_rows), len(x_rows[0])
    meat = [[0.0] * k for _ in range(k)]
    for row, w, ea, eb in zip(x_rows, weights, resid_a, resid_b):
        for i in range(k):
            for j in range(k):
                meat[i][j] += w * w * row[i] * row[j] * ea * eb
    scale = n / (n - k) if n > k else 1.0
    cov = _matmul(_matmul(xtwx_inv, meat), xtwx_inv)
    return [[scale * v for v in row] for row in cov]


def local_linear_jump(xs, ys, cutoff, bandwidth):
    """窗宽内的局部线性跳跃估计（等权，两侧各自斜率）。

    模型：y = b0 + tau·1{x>=cutoff} + b1·(x-c) + b2·(x-c)·1{x>=cutoff}
    返回 dict：tau、se、置信区间、两侧样本量。
    """
    chosen = [
        (x, y) for x, y in zip(xs, ys) if abs(x - cutoff) <= bandwidth
    ]
    if len(chosen) < 6:
        raise ValueError("窗宽内样本不足，无法估计")
    x_rows, y, w = [], [], []
    n_left = n_right = 0
    for x, yv in chosen:
        above = 1.0 if x >= cutoff else 0.0
        z = x - cutoff
        x_rows.append([1.0, above, z, above * z])
        y.append(yv)
        w.append(1.0)
        if above:
            n_right += 1
        else:
            n_left += 1
    beta, residuals, xtwx_inv = wls(x_rows, y, w)
    cov = hc1_cross_cov(x_rows, w, residuals, residuals, xtwx_inv)
    se = math.sqrt(max(cov[1][1], 0.0))
    return {
        "tau": beta[1],
        "se": se,
        "ci_low": beta[1] - Z_95 * se,
        "ci_high": beta[1] + Z_95 * se,
        "n_left": n_left,
        "n_right": n_right,
        "_fit": (x_rows, y, w, residuals, xtwx_inv),
    }


def fuzzy_wald(first_stage, reduced_form):
    """Wald 比：休息结果的跳跃 ÷ 获邀概率的跳跃，delta 法标准误。"""
    x_rows, _, w, resid_fs, xtwx_inv = first_stage["_fit"]
    _, _, _, resid_rf, _ = reduced_form["_fit"]
    cross = hc1_cross_cov(x_rows, w, resid_fs, resid_rf, xtwx_inv)
    fs, rf = first_stage["tau"], reduced_form["tau"]
    if abs(fs) < 1e-9:
        raise ValueError("第一阶段跳跃为零，无法构造 Wald 比")
    var_fs = first_stage["se"] ** 2
    var_rf = reduced_form["se"] ** 2
    cov_fs_rf = cross[1][1]
    ratio = rf / fs
    var = (
        var_rf / (fs * fs)
        + rf * rf * var_fs / (fs ** 4)
        - 2 * rf * cov_fs_rf / (fs ** 3)
    )
    se = math.sqrt(max(var, 0.0))
    return {
        "tau": ratio,
        "se": se,
        "ci_low": ratio - Z_95 * se,
        "ci_high": ratio + Z_95 * se,
    }


def pool_inverse_variance(estimates):
    """对若干范围的点估计做逆方差合并（不拼接原始分）。"""
    estimates = [e for e in estimates if e["se"] > 0]
    if not estimates:
        return None
    weights = [1.0 / (e["se"] ** 2) for e in estimates]
    total = sum(weights)
    tau = sum(w * e["tau"] for w, e in zip(weights, estimates)) / total
    se = math.sqrt(1.0 / total)
    return {
        "tau": tau,
        "se": se,
        "ci_low": tau - Z_95 * se,
        "ci_high": tau + Z_95 * se,
        "n_pooled": len(estimates),
    }
