"""按范围（季×区）执行断点分析与有效性核查。

每个范围使用自己的门槛；合并只对各范围估计做逆方差加权，
不把不同季区的原始分拼在一起回归。
"""
from . import dataset, estimate

# 稳健性窗宽：在主窗宽基础上加 1、2 分，观察结论是否变号
ROBUSTNESS_DELTAS = (0, 1, 2)


def choose_bandwidth(scores, cutoff, min_side_size):
    """满足两侧各至少 min_side_size 个观察的最小整数窗宽；达不到返回 None。"""
    scores = sorted(scores)
    for h in range(1, max(scores) - min(scores) + 2):
        left = sum(1 for s in scores if cutoff - h <= s < cutoff)
        right = sum(1 for s in scores if cutoff <= s <= cutoff + h)
        if left >= min_side_size and right >= min_side_size:
            return h
    return None


def _window(carers, scope, cutoff, h):
    return [
        c
        for c in carers
        if c["scope"] == scope and abs(c["score_max"] - cutoff) <= h
    ]


def _estimate_jump(window, cutoff, h, outcome, score_key="score_max"):
    xs, ys = [], []
    for c in window:
        value = c[outcome]
        if value is None:
            continue
        xs.append(c[score_key])
        ys.append(float(value))
    return estimate.local_linear_jump(xs, ys, cutoff, h)


def _sign(value):
    return 1 if value > 0 else (-1 if value < 0 else 0)


def analyze_scope(scope_row, carers, other_changes):
    """分析一个范围，返回估计、核查与可否记入扩容依据的判定。"""
    scope = scope_row["scope"]
    cutoff = scope_row["original"]
    min_side = scope_row["min_side_size"]
    scoped = [c for c in carers if c["scope"] == scope]
    h0 = choose_bandwidth([c["score_max"] for c in scoped], cutoff, min_side)

    result = {
        "scope": scope,
        "season": scope_row["season"],
        "district": scope_row["district"],
        "cutoff": cutoff,
        "candidates": {"lower": scope_row["lower"], "upper": scope_row["upper"]},
        "min_side_size": min_side,
        "n_carers": len(scoped),
        "bandwidth": h0,
    }
    if h0 is None:
        result.update(
            admissible=False,
            reasons=["窗宽内两侧观察数达不到 min_side_size，无法比较"],
        )
        return result

    window = _window(carers, scope, cutoff, h0)
    first_stage = _estimate_jump(window, cutoff, h0, "offered_any")
    reduced_form = _estimate_jump(window, cutoff, h0, "rest_total_min")
    service_form = _estimate_jump(window, cutoff, h0, "rest_service_min")
    wald = estimate.fuzzy_wald(first_stage, reduced_form)

    # 稳健性：换窗宽、换照护人分数口径、访谈缺失口径
    robustness = []
    for delta in ROBUSTNESS_DELTAS:
        h = h0 + delta
        w = _window(carers, scope, cutoff, h)
        rf = _estimate_jump(w, cutoff, h, "rest_total_min")
        robustness.append({"kind": f"窗宽{h}", "tau": rf["tau"], "sign": _sign(rf["tau"])})
    w_min = [c for c in window]
    rf_min = _estimate_jump(w_min, cutoff, h0, "rest_total_min", score_key="score_min")
    robustness.append(
        {"kind": "照护人分数取最小值", "tau": rf_min["tau"], "sign": _sign(rf_min["tau"])}
    )
    # 访谈缺失敏感性：拒访/未到随访期只计服务兑现休息
    imputed = []
    for c in window:
        clone = dict(c)
        if clone["rest_total_min"] is None:
            clone["rest_total_min"] = clone["rest_service_min"]
        imputed.append(clone)
    rf_imputed = _estimate_jump(imputed, cutoff, h0, "rest_total_min")
    robustness.append(
        {
            "kind": "拒访与未到随访期只计服务休息",
            "tau": rf_imputed["tau"],
            "sign": _sign(rf_imputed["tau"]),
        }
    )

    # 缺失与未兑现分列
    missing = {
        "refused": sorted(c["carer"] for c in window if c["interview_state"] == "refused"),
        "pending": sorted(c["carer"] for c in window if c["interview_state"] == "pending"),
        "missed_visits": sum(c["visits_missed"] for c in window),
        "offered_with_missed": sorted(
            c["carer"] for c in window if c["offered_any"] and c["visits_missed"] > 0
        ),
    }

    # 同期其他政策是否在同一门槛附近跳变
    concurrent = [
        {
            "policy": o["policy"],
            "from_score": o["from_score"],
            "distance": abs(o["from_score"] - cutoff),
        }
        for o in other_changes
        if o["season"] == scope_row["season"]
        and o["district"] == scope_row["district"]
        and abs(o["from_score"] - cutoff) <= h0
    ]

    reasons = []
    if first_stage["ci_low"] <= 0 <= first_stage["ci_high"]:
        reasons.append("门槛前后实际获邀概率没有可辨变化")
    if concurrent:
        reasons.append(
            "同一门槛附近有同期政策跳变（"
            + "、".join(f"{c['policy']}@{c['from_score']}" for c in concurrent)
            + "），跳变不能全归给喘息服务"
        )
    main_sign = _sign(reduced_form["tau"])
    if main_sign == 0:
        reasons.append("休息结果在门槛处没有可辨跳变")
    flipped = [r["kind"] for r in robustness if r["sign"] not in (0, main_sign)]
    if flipped:
        reasons.append("换合理比较范围或口径会变号：" + "、".join(flipped))

    result.update(
        first_stage=_strip(first_stage),
        reduced_form=_strip(reduced_form),
        service_form=_strip(service_form),
        wald=wald,
        window=[cutoff - h0, cutoff + h0],
        n_window=len(window),
        window_carers=sorted(c["carer"] for c in window),
        robustness=robustness,
        missing=missing,
        concurrent=concurrent,
        admissible=not reasons,
        reasons=reasons,
    )
    return result


def _strip(jump):
    return {k: v for k, v in jump.items() if not k.startswith("_")}


def analyze_all(tables):
    """全部分析：逐范围估计、合并、数据核查与可估计范围。"""
    carers = dataset.build_carer_table(tables)
    other_changes = tables["other_changes"]
    scopes = []
    for row in tables["cutoffs"]:
        scopes.append(analyze_scope(row, carers, other_changes))

    admissible = [s for s in scopes if s.get("admissible")]
    pooled = {
        "first_stage": estimate.pool_inverse_variance(
            [s["first_stage"] for s in admissible]
        ),
        "rest_total": estimate.pool_inverse_variance(
            [s["reduced_form"] for s in admissible]
        ),
        "rest_service": estimate.pool_inverse_variance(
            [s["service_form"] for s in admissible]
        ),
    }

    integrity = {
        "review_flip_count": dataset.review_flip_count(tables),
        "n_reviews": len(tables["score_reviews"]),
        "n_carers": len(carers),
        "n_applications": len(tables["applications"]),
        "interview_states": _count_by(carers, "interview_state"),
        "visits_missed_total": sum(c["visits_missed"] for c in carers),
    }
    return {"carers": carers, "scopes": scopes, "pooled": pooled, "integrity": integrity}


def _count_by(carers, key):
    counts = {}
    for c in carers:
        counts[c[key]] = counts.get(c[key], 0) + 1
    return counts


def estimable_scope_text(scope_result):
    """该范围结果能解释的人群描述。"""
    lo, hi = scope_result["window"]
    return (
        f"{scope_result['scope']}：仅解释锁定分在 [{lo}, {hi}] 内、"
        f"门槛 {scope_result['cutoff']} 附近的申请照护人"
    )
