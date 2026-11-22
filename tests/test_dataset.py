import unittest

from respite import dataset


def mini_tables():
    """两套申请同属一个照护人；一个兑现预约只接替部分责任。"""
    return {
        "applications": [
            {"application": "a1", "district": "east", "season": "fall",
             "beneficiary": "b1", "carer": "c1", "applied_on": "2026-09-01",
             "locked_score": 40, "availability": "weekday"},
            {"application": "a2", "district": "east", "season": "fall",
             "beneficiary": "b2", "carer": "c1", "applied_on": "2026-09-01",
             "locked_score": 44, "availability": "weekday"},
            {"application": "a3", "district": "east", "season": "fall",
             "beneficiary": "b3", "carer": "c2", "applied_on": "2026-09-01",
             "locked_score": 41, "availability": "weekend"},
        ],
        "decisions": [
            {"decision": "d1", "application": "a1", "offered": True,
             "basis": "written_exception", "made_on": "2026-09-07"},
            {"decision": "d2", "application": "a2", "offered": False,
             "basis": "ordinary", "made_on": "2026-09-07"},
            {"decision": "d3", "application": "a3", "offered": False,
             "basis": "ordinary", "made_on": "2026-09-07"},
        ],
        "score_reviews": [
            {"review": "r1", "application": "a3", "score": 50,
             "effective": "2026-09-05"},
        ],
        "care_intervals": [
            {"duty": "du1", "carer": "c1", "beneficiary": "b1", "week": 1,
             "start_min": 540, "stop_min": 660},
            {"duty": "du2", "carer": "c1", "beneficiary": "b2", "week": 1,
             "start_min": 600, "stop_min": 675},
            {"duty": "du3", "carer": "c2", "beneficiary": "b3", "week": 1,
             "start_min": 540, "stop_min": 660},
        ],
        "visits": [
            {"visit": "v1", "application": "a1", "week": 1, "state": "fulfilled",
             "start_min": 540, "stop_min": 690, "replaces": ["b1", "b2"]},
            {"visit": "v2", "application": "a1", "week": 2, "state": "missed",
             "start_min": 540, "stop_min": 690, "replaces": ["b1", "b2"]},
        ],
        "interviews": [
            {"interview": "i1", "application": "a1", "carer": "c1",
             "state": "refused", "other_rest_minutes": 30, "due_on": "2026-10-13"},
            {"interview": "i2", "application": "a2", "carer": "c1",
             "state": "observed", "other_rest_minutes": 20, "due_on": "2026-10-13"},
            {"interview": "i3", "application": "a3", "carer": "c2",
             "state": "pending", "other_rest_minutes": 0, "due_on": "2026-10-13"},
        ],
        "cutoffs": [
            {"scope": "fall-east", "season": "fall", "district": "east",
             "original": 43, "lower": 41, "upper": 45, "min_side_size": 2},
        ],
        "other_changes": [],
        "capacity": [],
        "next_duties": [],
        "next_commitments": [],
    }


class CarerTableTests(unittest.TestCase):
    def setUp(self):
        self.rows = {r["carer"]: r for r in dataset.build_carer_table(mini_tables())}

    def test_one_row_per_carer(self):
        self.assertEqual(sorted(self.rows), ["c1", "c2"])

    def test_scores_use_locked_not_review(self):
        # 复议把 a3 改到 50，但锁定分仍是 41
        self.assertEqual(self.rows["c2"]["score_max"], 41)
        self.assertEqual(self.rows["c1"]["score_max"], 44)
        self.assertEqual(self.rows["c1"]["score_min"], 40)

    def test_rest_dedupes_by_carer_across_weeks(self):
        # 第 1 周兑现 540-690 接替 b1+b2：540-675 计 135；第 2 周未兑现计 0
        self.assertEqual(self.rows["c1"]["rest_service_min"], 135)
        self.assertEqual(self.rows["c2"]["rest_service_min"], 0)

    def test_interview_precedence_observed_beats_refused(self):
        self.assertEqual(self.rows["c1"]["interview_state"], "observed")
        self.assertEqual(self.rows["c1"]["interview_min"], 20)
        self.assertEqual(self.rows["c1"]["rest_total_min"], 155)

    def test_pending_interview_not_counted(self):
        self.assertEqual(self.rows["c2"]["interview_state"], "pending")
        self.assertIsNone(self.rows["c2"]["rest_total_min"])

    def test_offer_flags(self):
        self.assertTrue(self.rows["c1"]["offered_any"])
        self.assertTrue(self.rows["c1"]["offered_by_exception"])
        self.assertFalse(self.rows["c2"]["offered_any"])
        self.assertEqual(self.rows["c1"]["visits_missed"], 1)


class ReviewFlipTests(unittest.TestCase):
    def test_counts_flips(self):
        self.assertEqual(dataset.review_flip_count(mini_tables()), 1)


if __name__ == "__main__":
    unittest.main()
