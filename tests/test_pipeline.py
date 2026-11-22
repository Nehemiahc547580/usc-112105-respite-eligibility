import json
import shutil
import tempfile
import unittest
from pathlib import Path

from respite import analysis, io, simulate

DATA = Path(__file__).resolve().parents[1] / "data"


class RealDataPipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tables = io.read_tables(DATA)
        cls.analysis = analysis.analyze_all(cls.tables)
        cls.simulation = simulate.simulate_all(cls.tables, cls.analysis)

    def test_fall_west_not_admissible_due_to_concurrent_policy(self):
        fw = next(s for s in self.analysis["scopes"] if s["scope"] == "fall-west")
        self.assertFalse(fw["admissible"])
        self.assertTrue(any("weekend_transport" in r for r in fw["reasons"]))

    def test_other_scopes_admissible(self):
        for s in self.analysis["scopes"]:
            if s["scope"] != "fall-west":
                self.assertTrue(s["admissible"], s["scope"])

    def test_first_stage_jump_positive(self):
        for s in self.analysis["scopes"]:
            self.assertGreater(s["first_stage"]["ci_low"], 0, s["scope"])

    def test_min_side_size_respected(self):
        for s in self.analysis["scopes"]:
            self.assertGreaterEqual(s["first_stage"]["n_left"], s["min_side_size"])
            self.assertGreaterEqual(s["first_stage"]["n_right"], s["min_side_size"])

    def test_missingness_reported_separately(self):
        for s in self.analysis["scopes"]:
            self.assertIn("refused", s["missing"])
            self.assertIn("pending", s["missing"])
            self.assertIn("missed_visits", s["missing"])

    def test_locked_commitments_hold_two_segment_household(self):
        households = self.simulation["locked_households"]
        self.assertIn("fall-west-01", households)
        self.assertEqual(len(households["fall-west-01"]), 2)

    def test_unmatched_commitments_flagged(self):
        ids = {c["commitment"] for c in self.simulation["unmatched_commitments"]}
        self.assertEqual(ids, {"c1", "c3"})

    def test_fall_west_policies_have_no_evidence(self):
        for p in self.simulation["policies"]:
            if p["scope"] == "fall-west":
                if p["policy"] == "keep":
                    self.assertEqual(p["expected"]["minutes"], 0)
                else:
                    self.assertFalse(p["evidence"]["usable"], p["policy"])
                    self.assertIsNone(p["expected"])

    def test_data_version_tracks_inputs(self):
        v1 = io.data_version(DATA)
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            for path in DATA.glob("*.json*"):
                shutil.copy(path, tmp / path.name)
            self.assertEqual(io.data_version(tmp), v1)
            lines = (tmp / "applications.jsonl").read_text(encoding="utf-8").splitlines()
            record = json.loads(lines[0])
            record["locked_score"] += 1
            lines[0] = json.dumps(record, ensure_ascii=False)
            (tmp / "applications.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
            self.assertNotEqual(io.data_version(tmp), v1)

    def test_manifest_violation_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            for path in DATA.glob("*.json*"):
                shutil.copy(path, tmp / path.name)
            lines = (tmp / "decisions.jsonl").read_text(encoding="utf-8").splitlines()
            record = json.loads(lines[0])
            del record["basis"]
            lines[0] = json.dumps(record, ensure_ascii=False)
            (tmp / "decisions.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                io.read_tables(tmp)


class ApproveTests(unittest.TestCase):
    def run_cli(self, argv):
        from respite import cli

        cli.main(argv)

    def test_approve_lower_writes_realizable_slots(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.run_cli(
                ["approve", "--data", str(DATA), "--out", tmp,
                 "--scope", "fall-east", "--policy", "lower"]
            )
            record = json.loads(
                (Path(tmp) / "decision-fall-east-lower.json").read_text(encoding="utf-8")
            )
            self.assertEqual(record["decision"]["threshold"], 41)
            self.assertTrue(record["evidence_usable"])
            self.assertTrue(record["realizable_slots"])
            # 签收承诺原样保留，未被再分配
            self.assertEqual(
                {c["commitment"] for c in record["locked_commitments"]},
                {"c1", "c2", "c3"},
            )

    def test_approve_reserve_marks_window_for_verification(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.run_cli(
                ["approve", "--data", str(DATA), "--out", tmp,
                 "--scope", "fall-west", "--policy", "reserve"]
            )
            record = json.loads(
                (Path(tmp) / "decision-fall-west-reserve.json").read_text(encoding="utf-8")
            )
            # 证据不可归因的范围：整个窗内人群都列入继续核查
            fw = next(
                s for s in analysis.analyze_all(io.read_tables(DATA))["scopes"]
                if s["scope"] == "fall-west"
            )
            self.assertEqual(
                set(record["continue_verification"]) >= set(fw["window_carers"]),
                True,
            )
            self.assertEqual(record["decision"]["threshold"], 48)


if __name__ == "__main__":
    unittest.main()
