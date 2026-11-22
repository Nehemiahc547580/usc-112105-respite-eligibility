import unittest

from respite.rest import complete_rest_minutes, merge_blocks


class CompleteRestTests(unittest.TestCase):
    def test_single_duty_fully_replaced(self):
        duties = [(530, 660, "a")]
        visits = [(540, 690, {"a"})]
        self.assertEqual(complete_rest_minutes(duties, visits), 120)

    def test_gap_outside_visit_does_not_count(self):
        duties = [(530, 660, "a")]
        visits = [(560, 600, {"a"})]
        self.assertEqual(complete_rest_minutes(duties, visits), 40)

    def test_second_duty_unreplaced_blocks_rest(self):
        # 同期两项责任，只有一项被接替：重叠段不算完整休息
        duties = [(530, 660, "a"), (600, 675, "b")]
        visits = [(540, 690, {"a"})]
        self.assertEqual(complete_rest_minutes(duties, visits), 60)  # 仅 540-600

    def test_one_visit_can_replace_two_beneficiaries(self):
        duties = [(530, 660, "a"), (600, 675, "b")]
        visits = [(540, 690, {"a", "b"})]
        self.assertEqual(complete_rest_minutes(duties, visits), 135)  # 540-675

    def test_real_data_pattern_thirty_minutes(self):
        # 与资料中 fall-east-01 相同的结构：一名受照料人始终无人接替
        duties = [(530, 660, "a"), (600, 675, "b"), (530, 660, "c")]
        visits = [(540, 690, {"a", "b"})]
        self.assertEqual(complete_rest_minutes(duties, visits), 15)  # 仅 660-675

    def test_no_duties_no_rest(self):
        self.assertEqual(complete_rest_minutes([], [(540, 690, {"a"})]), 0)

    def test_no_visit_no_rest(self):
        self.assertEqual(complete_rest_minutes([(530, 660, "a")], []), 0)


class MergeBlocksTests(unittest.TestCase):
    def test_overlapping_duties_merge(self):
        blocks = merge_blocks([(555, 660, "a"), (580, 680, "b")])
        self.assertEqual(blocks, [(555, 680, ["a", "b"])])

    def test_separate_duties_stay_separate(self):
        blocks = merge_blocks([(540, 600, "a"), (600, 660, "b")])
        self.assertEqual(len(blocks), 2)

    def test_chain_merges_through(self):
        blocks = merge_blocks([(540, 600, "a"), (590, 650, "b"), (640, 700, "c")])
        self.assertEqual(blocks, [(540, 700, ["a", "b", "c"])])


if __name__ == "__main__":
    unittest.main()
