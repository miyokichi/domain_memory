"""Independent local review, application, withdrawal, and case boundaries."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts import inspection as store, model_mcp as mcp


class ReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.inbox = store.inbox(self.base)
        self.enter = patch.object(mcp, "DATA_DIR", self.base)
        self.enter.start()
        self.addCleanup(self.enter.stop)
        for letter in "AB":
            path = store.ROOT / f"examples/inspection/inspection-{letter}.xlsx"
            (self.inbox / path.name).write_bytes(path.read_bytes())

    def call(self, name, **args):
        result = mcp.call(name, args)
        self.assertFalse(result["isError"], result)
        return result["structuredContent"]

    def judge(self, name="inspection-A.xlsx"):
        return self.call("judge_workbook", filename=name)["results"]

    def test_feedback_is_scoped_and_reversible(self):
        first = self.judge()
        index = next(i for i, row in enumerate(first) if row["status"] == "OK")
        original = first[index]
        case = original["case_id"]
        report = self.call("report_discrepancy", case_id=case, note="模擬記録と不一致")
        self.assertTrue(report["pending"])
        (self.inbox / "inspection-A.xlsx").rename(self.inbox / "別名.xlsx")
        waiting = self.judge("別名.xlsx")
        self.assertEqual(waiting[index]["status"], "hold")
        self.assertEqual(waiting[index]["reason"], "pending_review")
        self.assertEqual(waiting[index]["calculation"]["status"], "OK")
        for i, (x, y) in enumerate(zip(first, waiting, strict=True)):
            if i != index:
                self.assertEqual(x["status"], y["status"])
        self.assertNotIn(case, {r["case_id"] for r in self.judge("inspection-B.xlsx")})
        with self.assertRaises(store.InspectionError):
            store.record(self.base, case, "correct", "照合", nm=198, event_id=report["event_id"])
        evidence = "合成測定記録 第1版 p.2"
        change = store.record(self.base, case, "correct", "誤記を確認", evidence=evidence,
                              nm=198, event_id=report["event_id"])
        revised = self.judge("別名.xlsx")[index]
        self.assertEqual(revised["input"], original["input"])
        self.assertEqual(revised["measured_diameter_nm"], 198)
        self.assertEqual(revised["status"], "NG")
        self.assertEqual(revised["correction"]["evidence"], evidence)
        with self.assertRaises(store.InspectionError):
            store.record(self.base, case, "withdraw", "古い事象", evidence=evidence, event_id=report["event_id"])
        withdrawn = store.record(self.base, case, "withdraw", "訂正根拠に疑義",
                                 evidence="合成連絡 第1版 #3", event_id=change["event_id"])
        self.assertEqual(self.judge("別名.xlsx")[index]["reason"], "pending_review")
        store.record(self.base, case, "confirm_original", "原票通り", evidence="合成再確認 第2版 p.4",
                     event_id=withdrawn["event_id"])
        self.assertEqual(self.judge("別名.xlsx")[index]["status"], "OK")
        history = self.call("case_history", case_id=case)
        self.assertEqual([r["decision"]["status"] for r in reversed(history["judgments"])],
                         ["OK", "hold", "NG", "hold", "OK"])
        self.assertEqual(len(history["events"]), 4)
        self.assertEqual(history["judgments"][-1]["id"], original["judgment_id"])

    def test_input_errors_and_no_mcp_approval(self):
        self.assertEqual(len(self.call("list_workbooks")["filenames"]), 2)
        (self.inbox / "broken.xlsx").write_bytes(b"not an xlsx")
        for name in ("../inspection-A.xlsx", "folder/sub.xlsx", "a.xlsx:stream", "C:\\a.xlsx",
                     "a.txt", "broken.xlsx", "absent.xlsx", None):
            self.assertTrue(mcp.call("judge_workbook", {"filename": name})["isError"])
        self.assertFalse((self.base / "inspections.sqlite3").exists())
        for name in ["approve", "withdraw", "correct", "confirm_original"]:
            self.assertTrue(mcp.call(name, {"case_id": "not-found"})["isError"])
        for args in ({"case_id": "fake", "note": "x"}, {"case_id": "x", "note": "", "nm": 200}):
            self.assertTrue(mcp.call("report_discrepancy", args)["isError"])

    def test_model_failure_never_records_a_decision(self):
        with patch.object(store, "predict", side_effect=ValueError("lean failed")):
            result = mcp.call("judge_workbook", {"filename": "inspection-A.xlsx"})
            self.assertTrue(result["isError"])
        with store.transaction(self.base) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM judgments").fetchone()[0], 0)

    def test_effective_dates_and_original_file_are_distinct_from_recording_time(self):
        name = "inspection-A.xlsx"
        def day(value):
            result = self.call("judge_workbook", filename=name, inspection_date=value)
            return next(r for r in result["results"] if r["input"]["via"] == "A-103")
        rows = [day(d) for d in ("2026-12-31", "2027-01-01", "2027-02-14", "2027-02-15", "")]
        self.assertEqual([r.get("reason", r["status"]) for r in rows],
                         ["OK", "NG", "rule_withdrawn", "NG", "unconfirmed_inspection_date"])
        history = self.call("case_history", case_id=rows[0]["case_id"])["judgments"]
        self.assertEqual(len(history), 5)
        self.assertEqual(history[0]["decision"]["inspection_date"], "")
        self.assertEqual(history[-1]["decision"]["inspection_date"], "2026-12-31")
        self.assertTrue(all(r["recorded_at"].endswith("+00:00") for r in history))
        self.assertTrue(mcp.call("judge_workbook", {"filename": name, "inspection_date": None})["isError"])

    def test_impact_is_scoped_and_does_not_write_judgments(self):
        args = {"filename": "inspection-A.xlsx", "before_date": "2026-12-31", "after_date": "2027-01-01"}
        first = self.call("judge_workbook", filename=args["filename"], inspection_date=args["before_date"])
        case = first["results"][0]["case_id"]
        self.call("report_discrepancy", case_id=case, note="照合中")
        impact = self.call("compare_workbook", **args)
        self.assertEqual(sum(impact["counts"].values()), len(first["results"]))
        self.assertEqual(impact["counts"]["pending_review"], 1)
        self.assertEqual(impact["counts"]["status_changed"], 1)
        self.assertEqual(impact["counts"]["basis_changed"], 2)
        self.assertEqual(len(store.case_history(self.base, case)["judgments"]), 1)
        self.assertEqual(store.pending(self.base)[0]["decision"]["case_id"], case)
        second = self.call("judge_workbook", filename=args["filename"], inspection_date=args["after_date"])
        for x, y, effect in zip(first["results"], second["results"], impact["results"], strict=True):
            if effect["case_id"] != case:
                self.assertEqual(effect["before"]["status"], x["status"])
            self.assertEqual(effect["after"]["status"], y["status"])
        for invalid in ("2025-12-01", "2027-04-31", ""):
            self.assertTrue(mcp.call("compare_workbook", dict(args, after_date=invalid))["isError"])
