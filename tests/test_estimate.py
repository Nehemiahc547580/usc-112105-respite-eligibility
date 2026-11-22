import unittest

from respite import estimate


class WlsTests(unittest.TestCase):
    def test_recovers_exact_line(self):
        xs = [[1.0, float(x)] for x in range(-5, 6)]
        y = [3.0 + 2.0 * row[1] for row in xs]
        beta, residuals, _ = estimate.wls(xs, y, [1.0] * len(xs))
        self.assertAlmostEqual(beta[0], 3.0, places=8)
        self.assertAlmostEqual(beta[1], 2.0, places=8)
        self.assertTrue(all(abs(r) < 1e-8 for r in residuals))

    def test_singular_matrix_raises(self):
        xs = [[1.0, 1.0], [1.0, 1.0]]
        with self.assertRaises(ValueError):
            estimate.wls(xs, [1.0, 2.0], [1.0, 1.0])


class LocalLinearTests(unittest.TestCase):
    def test_jump_on_step_function(self):
        xs = list(range(-4, 5))
        ys = [10.0 if x < 0 else 25.0 for x in xs]
        out = estimate.local_linear_jump(xs, ys, cutoff=0, bandwidth=4)
        self.assertAlmostEqual(out["tau"], 15.0, places=6)
        self.assertEqual(out["n_left"], 4)
        self.assertEqual(out["n_right"], 5)

    def test_no_jump(self):
        xs = list(range(-4, 5))
        ys = [2.0 * x for x in xs]
        out = estimate.local_linear_jump(xs, ys, cutoff=0, bandwidth=4)
        self.assertAlmostEqual(out["tau"], 0.0, places=6)

    def test_bandwidth_excludes_outside(self):
        xs = list(range(-8, 9))
        ys = [0.0 if x < 0 else 100.0 for x in xs]
        narrow = estimate.local_linear_jump(xs, ys, cutoff=0, bandwidth=3)
        self.assertEqual(narrow["n_left"] + narrow["n_right"], 7)

    def test_too_few_observations_raises(self):
        with self.assertRaises(ValueError):
            estimate.local_linear_jump([0, 1], [1.0, 2.0], cutoff=0, bandwidth=5)


class WaldTests(unittest.TestCase):
    def test_ratio_recovers_known_effect(self):
        # 构造：获邀概率跳 0.5，休息跳 30，Wald 比应为 60
        xs = list(range(-4, 5))
        offered = [0.2 if x < 0 else 0.7 for x in xs]
        rest = [5.0 + 0.2 * 60 if x < 0 else 5.0 + 0.7 * 60 for x in xs]
        fs = estimate.local_linear_jump(xs, offered, cutoff=0, bandwidth=4)
        rf = estimate.local_linear_jump(xs, rest, cutoff=0, bandwidth=4)
        wald = estimate.fuzzy_wald(fs, rf)
        self.assertAlmostEqual(wald["tau"], 60.0, places=4)

    def test_zero_first_stage_raises(self):
        xs = list(range(-4, 5))
        flat = [1.0] * len(xs)
        fs = estimate.local_linear_jump(xs, flat, cutoff=0, bandwidth=4)
        rf = estimate.local_linear_jump(xs, flat, cutoff=0, bandwidth=4)
        with self.assertRaises(ValueError):
            estimate.fuzzy_wald(fs, rf)


class PoolTests(unittest.TestCase):
    def test_inverse_variance_weights_precise_estimate(self):
        pooled = estimate.pool_inverse_variance(
            [
                {"tau": 10.0, "se": 1.0},
                {"tau": 20.0, "se": 10.0},
            ]
        )
        self.assertLess(abs(pooled["tau"] - 10.0), abs(pooled["tau"] - 20.0))
        self.assertAlmostEqual(pooled["se"], (1 / (1 / 1.0 + 1 / 100.0)) ** 0.5)


if __name__ == "__main__":
    unittest.main()
