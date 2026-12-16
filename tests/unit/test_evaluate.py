"""Use miniature synthetic controls. No transfer files or answers are loaded here."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.evaluate import checked_bytes, score


class ScoreTests(unittest.TestCase):
    def setUp(self):
        self.gold = [
            dict(id="1", status="OK", source="A", nm=10, rule="r1", reason=None),
            dict(id="2", status="hold", source=None, nm=None, rule=None, reason="missing"),
        ]
        self.rows = [dict(x, input=None) for x in self.gold]

    def test_same_status_can_hide_wrong_evidence_or_reason(self):
        for field, value in (("source", "B"), ("nm", 20), ("rule", "r2")):
            rows = [dict(self.rows[0], **{field: value}), dict(self.rows[1], reason="unit")]
            actual = score(self.gold, rows)
            self.assertEqual(actual["status"], 2)
            self.assertEqual(actual["exact"], 0)
            self.assertEqual(actual["evidence"], 0)
            self.assertEqual(actual["reason"], 0)

    def test_abstention_and_false_assertion_are_separate(self):
        held = score(self.gold, [dict(self.rows[1], id="1"), self.rows[1]])
        self.assertEqual((held["exact"], held["false_assertions"]), (1, 0))
        asserted = score(self.gold, [self.rows[0], dict(self.rows[0], id="2")])
        self.assertEqual((asserted["exact"], asserted["false_assertions"]), (1, 1))

    def test_no_partial_or_invalid_result(self):
        for batch in ([], self.rows[:1], self.rows[::-1], self.rows * 2,
                      [self.rows[0], self.rows[0]], [self.rows[0], dict(self.rows[1], status="error")]):
            with self.assertRaises(ValueError):
                score(self.gold, batch)

    def test_changed_bytes_are_not_scored(self):
        with TemporaryDirectory() as folder:
            file = Path(folder) / "test"
            file.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                checked_bytes(file, "incorrect")
