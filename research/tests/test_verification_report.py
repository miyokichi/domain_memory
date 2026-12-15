from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from demo_verification import ROOT, simulate, read, archived
from report_verification import transitions, metrics, evaluate


class VerificationReportTests(unittest.TestCase):
    def test_hold_is_neither_correct_nor_wrong(self):
        a=dict(x="hold",y="wrong",z="correct")
        b=dict(x="wrong",y="hold",z="wrong")
        diff=transitions(a,b)
        self.assertEqual(diff["hold_to_wrong"],["x"])
        self.assertEqual(diff["wrong_to_hold"],["y"])
        self.assertEqual(diff["correct_to_wrong"],["z"])
        self.assertFalse(diff["wrong_to_correct"])

    def test_zero_decisions(self):
        m=metrics(dict(x="hold"),dict(x="include"))
        self.assertIsNone(m["precision"])
        self.assertEqual(m["decision_rate"],0)

    def test_missing_archive(self):
        with TemporaryDirectory(dir=ROOT) as d:
            with self.assertRaises(FileNotFoundError):
                archived(Path(d))

    def test_isolation_enumeration_and_replay(self):
        with TemporaryDirectory(dir=ROOT) as d:
            p=Path(d)/"trial"
            self.assertTrue(simulate(p)["verified"])
            with self.assertRaises(FileExistsError):
                simulate(p)
            files=read(p/"manifest.json")["predictor_files"]
            self.assertFalse(set(files)&{"score.py","reference.py","answers.json","RESULTS.md"})
            data=evaluate(p)
            self.assertEqual(data["contract"],[45,45])
            self.assertEqual(len(data["orders"]),24)
            for row in data["stress"].values():
                self.assertEqual(row["gap_total"],13)
                self.assertEqual(row["false_gap"],0)
                self.assertEqual(row["gap_detected"]+row["false_single"]+row["missed_unresolved"],13)
            result=data["archive"]["split/2/M4"]
            self.assertEqual(sorted(result["changes"]["initial"]["hold_to_wrong"]),["t8","u4"])
            self.assertEqual(result["hidden"],{"H03":["p3"]})
            self.assertEqual(data["archive"]["split/2/N9"]["hidden"],{"H02":["p2","p4"]})
            self.assertEqual(data["archive"]["split/2/L7"]["exact"],17)
            with (p/"predictions.json").open("ab") as f:
                f.write(b" ")
            with self.assertRaises(ValueError):
                evaluate(p)

    def test_bad_parent_never_replaced_by_synthetic(self):
        with TemporaryDirectory(dir=ROOT) as d, patch("demo_verification.archived",side_effect=ValueError("missing")):
            p=Path(d)/"trial"
            self.assertFalse(simulate(p)["verified"])
            result=evaluate(p)
            self.assertIsNone(result["archive"])
            self.assertEqual(result["contract"],[45,45])
