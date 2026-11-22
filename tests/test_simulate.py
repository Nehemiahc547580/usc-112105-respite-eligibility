import unittest

from respite import simulate


def mini_tables():
    return {
        "applications": [
            {"application": "a1", "district": "east", "season": "fall",
             "beneficiary": "b1", "carer": "hi", "applied_on": "2026-09-01",
             "locked_score": 45, "availability": "weekday"},
            {"application": "a2", "district": "east", "season": "fall",
             "beneficiary": "b2", "carer": "mid", "applied_on": "2026-09-01",
             "locked_score": 43, "availability": "weekday"},
            {"application": "a3", "district": "east", "season": "fall",
             "beneficiary": "b3", "carer": "lo", "applied_on": "2026-09-01",
             "locked_score": 41, "availability": "weekday"},
            {"application": "a4", "district": "east", "season": "fall",
             "beneficiary": "b4", "carer": "committed", "applied_on": "2026-09-01",
             "locked_score": 50, "availability": "weekday"},
        ],
        "decisions": [],
        "score_reviews": [],
        "care_intervals": [],
        "visits": [],
        "interviews": [],
        "cutoffs": [
            {"scope": "fall-east", "season": "fall", "district": "east",
             "original": 43, "lower": 41, "upper": 45, "min_side_size": 2},
        ],
        "other_changes": [],
        "capacity": [
            {"slot": "e-weekday", "district": "east", "time_kind": "weekday",
             "total": 2, "already_promised": 1},
        ],
        "next_duties": [
            {"request": "n1", "carer": "hi", "beneficiary": "b1",
             "district": "east", "time_kind": "weekday", "start": 540,
             "stop": 660, "desired_minutes": 60},
            {"request": "n2", "carer": "mid", "beneficiary": "b2",
             "district": "east", "time_kind": "weekday", "start": 540,
             "stop": 660, "desired_minutes": 60},
            {"request": "n3", "carer": "lo", "beneficiary": "b3",
             "district": "east", "time_kind": "weekday", "start": 540,
             "stop": 660, "desired_minutes": 60},
            {"request": "n4", "carer": "committed", "beneficiary": "b4",
             "district": "east", "time_kind": "weekday", "start": 540,
             "stop": 660, "desired_minutes": 60},
        ],
        "next_commitments": [
            {"commitment": "c1", "carer": "committed", "beneficiary": "b4",
             "slot": "e-weekday", "start": 540, "stop": 650, "state": "signed"},
        ],
    }


def analysis_stub():
    return {
        "scopes": [
            {
                "scope": "fall-east",
                "admissible": True,
                "window": [39, 47],
                "reduced_form": {"tau": 100.0},
            }
        ]
    }


class RemainingBlockTests(unittest.TestCase):
    def test_signed_commitment_offsets_matching_duty(self):
        blocks, locked = simulate.remaining_blocks(mini_tables())
        # committed 的 b4 责任 540-660 与签收 540-650 重叠 110>=60，已抵减
        self.assertEqual(blocks["committed"], [])
        self.assertEqual(len(blocks["hi"]), 1)

    def test_commitment_not_counted_twice_in_capacity(self):
        tables = mini_tables()
        blocks, _ = simulate.remaining_blocks(tables)
        out = simulate.simulate_all(tables, analysis_stub())
        keep = next(p for p in out["policies"] if p["policy"] == "keep")
        # 容量 2，签收占 1，剩 1；committed 无剩余需求，不再占用
        self.assertEqual(keep["slots"]["e-weekday"]["remaining_after"], 0)


class PolicySimulationTests(unittest.TestCase):
    def setUp(self):
        self.out = simulate.simulate_all(mini_tables(), analysis_stub())

    def policy(self, name):
        return next(p for p in self.out["policies"] if p["policy"] == name)

    def test_threshold_equality_is_eligible(self):
        # mid 的分数 43 等于原门槛，在合格侧
        keep = self.policy("keep")
        self.assertEqual(keep["n_eligible"], 3)  # hi, mid, committed

    def test_lower_adds_lower_scored_carer(self):
        lower = self.policy("lower")
        self.assertEqual(lower["newly_added"], ["lo"])

    def test_score_priority_under_scarcity(self):
        # 只剩 1 个名额：hi(45) 先于 mid(43)
        keep = self.policy("keep")
        assigned = {a["carer"] for a in keep["assigned"]}
        self.assertEqual(assigned, {"hi"})
        todo_carers = {t["carer"] for t in keep["todos"]}
        self.assertIn("mid", todo_carers)

    def test_commitment_never_reassigned(self):
        for p in self.out["policies"]:
            self.assertNotIn("committed", {a["carer"] for a in p["assigned"]})
        locked = self.out["locked_commitments"]
        self.assertEqual(len(locked), 1)
        self.assertEqual(locked[0]["carer"], "committed")

    def test_expected_gain_only_for_covered_newly_added(self):
        lower = self.policy("lower")
        # lo 新增但容量已满，未被覆盖 → 预期收益为 0 人
        self.assertEqual(lower["expected"]["carers"], 0)
        self.assertEqual(lower["expected"]["minutes"], 0)

    def test_upper_expected_loss_counts_only_previously_covered(self):
        upper = self.policy("upper")
        # 门槛 45：mid(43) 移出，但维持方案下 mid 本就未被覆盖 → 损失 0
        self.assertEqual(upper["newly_removed"], ["mid"])
        self.assertEqual(upper["expected"]["carers"], 0)


if __name__ == "__main__":
    unittest.main()
