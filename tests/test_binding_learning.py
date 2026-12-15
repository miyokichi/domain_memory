"""Regression tests for resolving a previously approved hold."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from src.domain_memory.demo import BASE, HEADER, query, review, test as case
from src.domain_memory.learn import learn_header
from src.domain_memory.memory import Memory, decide
from src.domain_memory.server import read


ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "examples"
LOCATION = "評価!G8"
CHANGE = dict(kind="resolved_mapping", finding_id="demo4:1",
              reason="L2の測定結果 / CD が実測欄であると確認した")


def correction():
    snapshot = review(4, "new.xlsx", "L2", LOCATION,
                      "new.xlsx L2 評価!G8 測定結果 / CD は実測", "correction")
    snapshot["log"][0]["confirmed_binding"] = dict(
        BASE, report="寸法評価", layout="L2", header=HEADER, role="measured",
        source="new.xlsx", revision="L2", location=LOCATION)
    return snapshot


def layout(cases):
    return next(t for t in cases if t["name"] == "layout")


class BindingLearning(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "memory.sqlite3"
        self.memory = Memory(self.path)
        self.addCleanup(self.memory.close)
        for i in (1, 2):
            self.memory.import_review(read(EX / f"{i}_review.json"))
            draft = self.memory.propose(read(EX / f"{i}_patch.json"))["draft"]
            if i == 2:
                view = self.memory.review_binding(draft)
                self.memory.confirm_binding(draft, "fixture", view["candidate_hash"])
            self.memory.approve(draft, read(EX / f"{i}_suite.json"), "fixture")
        self.previous = read(EX / "2_suite.json")
        self.cases = deepcopy(self.previous)
        self.original = layout(self.previous)["query"]
        layout(self.cases).update(
            expect={"result": "OK", "rule.revision": "A", "cell.location": LOCATION},
            expect_change=CHANGE.copy())

    def propose(self, snapshot=None):
        self.memory.import_review(snapshot or correction())
        corrected = deepcopy(self.original)
        for cell in corrected["cells"]:
            cell["source"] = "new.xlsx"
        edit = learn_header(self.memory, "demo4:1", corrected, LOCATION)
        return self.memory.propose(edit)["draft"]

    def test_reproduction_without_change_reason(self):
        snapshot = correction()
        del snapshot["log"][0]["confirmed_binding"]
        draft = self.propose(snapshot)
        unchanged = self.memory.evaluate(draft, self.previous)
        self.assertEqual([t["name"] for t in unchanged["tests"] if not t["correct"]], ["layout"])
        del layout(self.cases)["expect_change"]
        report = self.memory.evaluate(draft, self.cases)
        self.assertEqual(sum(t["correct"] for t in report["tests"]), 11)
        self.assertTrue(report["targeted"])
        self.assertEqual([t["name"] for t in report["changed_expectations"]], ["layout"])
        self.assertFalse(report["passed"])
        with self.assertRaises(ValueError):
            self.memory.approve(draft, self.cases, "qa")

    def test_t01_t02_t07_only_confirmed_layout_changes_on_approval(self):
        old = self.memory.version()[1]
        before = self.memory.check(self.original)
        self.assertEqual(before["reason"], "missing_measurement")
        draft = self.propose()
        report = self.memory.evaluate(draft, self.cases)
        self.assertTrue(all(row["correct"] for row in report["tests"]))
        self.assertTrue(report["targeted"])
        self.assertEqual(self.memory.version()[0], 2)
        self.assertEqual(self.memory.check(self.original)["result"], "UNKNOWN")
        self.assertTrue(report["passed"])
        change, = report["changed_expectations"]
        self.assertTrue(change["allowed"])
        self.assertEqual(change["code"], "resolved_mapping")
        self.assertEqual(change["before"]["diagnosis"], "unmapped_header")
        self.assertEqual(change["after"]["cell"]["source"], "lot-A.xlsx")
        self.assertEqual(change["expect_change"], CHANGE)
        self.memory.approve(draft, self.cases, "qa", accept_diff=report["diff_hash"])
        answer = self.memory.check(self.original)
        self.assertEqual((answer["result"], answer["margin_nm"]), ("OK", "5"))
        self.assertEqual(answer["rule"]["revision"], "A")
        self.assertEqual(answer["cell"], self.original["cells"][1])
        self.assertEqual(answer["binding"]["source"], "new.xlsx")
        self.assertEqual(self.memory.version(2)[1], old)
        for row in self.previous:
            if row["name"] != "layout":
                self.assertEqual(decide(old, row["query"]), decide(self.memory.version()[1], row["query"]))
        history = self.memory.db.execute("SELECT response FROM decisions WHERE id=?",
                                         (before["decision_id"],)).fetchone()
        self.assertEqual(json.loads(history[0])["result"], "UNKNOWN")

    def test_t09_omit_duplicate_or_change_input(self):
        draft = self.propose()
        modified = deepcopy(self.cases)
        layout(modified)["query"]["cells"][1]["source"] = "new.xlsx"
        for cases in (self.cases[1:], self.cases + self.cases[:1], modified):
            self.assertFalse(self.memory.evaluate(draft, cases)["passed"])
            with self.assertRaises(ValueError):
                self.memory.approve(draft, cases, "qa")

    def test_no_other_expectation_changes_even_when_correct(self):
        draft = self.propose()
        for name in ("lower", "boundary", "design only"):
            with self.subTest(name=name):
                cases = deepcopy(self.cases)
                row = next(t for t in cases if t["name"] == name)
                row["expect_change"] = CHANGE
                row["expect"]["rule.source"] = "GDR.pdf"
                report = self.memory.evaluate(draft, cases)
                self.assertTrue(all(t["correct"] for t in report["tests"]))
                self.assertFalse(report["passed"])
                self.assertFalse(next(c for c in report["changed_expectations"]
                                      if c["name"] == name)["allowed"])

    def test_t08_missing_or_unrelated_change_metadata(self):
        draft = self.propose()
        for metadata in (None, {}, dict(CHANGE, reason=" "), dict(CHANGE, kind="rule"),
                         dict(CHANGE, finding_id="demo2:1")):
            layout(self.cases)["expect_change"] = metadata
            report = self.memory.evaluate(draft, self.cases)
            self.assertFalse(report["passed"])
            self.assertFalse(report["changed_expectations"][0]["allowed"])
            self.assertEqual(self.memory.version()[0], 2)

    def test_correct_result_cannot_hide_wrong_cell_or_rule(self):
        draft = self.propose()
        for field, value in (("cell.location", "評価!D8"), ("cell.source", "new.xlsx"),
                             ("rule.revision", "B"), ("rule.min_nm", 190)):
            with self.subTest(field=field):
                cases = deepcopy(self.cases)
                layout(cases)["expect"][field] = value
                report = self.memory.evaluate(draft, cases)
                self.assertFalse(report["passed"])
                self.assertEqual(report["changed_expectations"][0]["code"], "expectation_mismatch")
                self.assertNotIn("diff_hash", report)

    def test_t09_diff_cannot_authorize_sibling_or_stale_draft(self):
        draft = self.propose()
        sibling = self.propose()
        digest = self.memory.evaluate(draft, self.cases)["diff_hash"]
        with self.assertRaisesRegex(ValueError, "accept-diff"):
            self.memory.approve(sibling, self.cases, "qa", accept_diff=digest)
        other = self.memory.evaluate(sibling, self.cases)["diff_hash"]
        self.memory.approve(draft, self.cases, "qa", accept_diff=digest)
        with self.assertRaisesRegex(ValueError, "stale draft"):
            self.memory.approve(sibling, self.cases, "qa", accept_diff=other)

    def test_t08_confirmation_must_match_cited_user_event(self):
        for field, value in (("role", "design"), ("layout", "L1"), ("line", "OLD"),
                             ("header", "CD"), ("source", "other.xlsx"),
                             ("revision", "L3"), ("location", "評価!D8")):
            with self.subTest(field=field):
                snapshot = correction()
                snapshot["log"][0]["confirmed_binding"][field] = value
                self.assert_unconfirmed(snapshot, field)

    def assert_unconfirmed(self, snapshot, suffix):
        # Keep independent findings in the same temporary database.
        fid = "demo4:" + suffix
        snapshot["findings"][0]["id"] = fid
        self.memory.import_review(snapshot)
        edit = dict(read(EX / "2_patch.json"), finding_id=fid, source="new.xlsx",
                    revision="L2", layout="L2")
        draft = self.memory.propose(edit)["draft"]
        layout(self.cases)["expect_change"]["finding_id"] = fid
        report = self.memory.evaluate(draft, self.cases)
        self.assertFalse(report["passed"])
        self.assertEqual(report["changed_expectations"][0]["code"], "unconfirmed_binding")

    def test_t08_unlinked_or_automated_confirmation(self):
        snapshot = correction()
        del snapshot["log"][0]["confirmed_binding"]
        self.assert_unconfirmed(snapshot, "text")
        snapshot = correction()
        snapshot["findings"][0]["documents"][0]["log_ids"] = ["unrelated"]
        self.assert_unconfirmed(snapshot, "unlinked")
        snapshot = correction()
        snapshot["log"][0].update(role="tool", succeeded=True)
        self.assert_unconfirmed(snapshot, "tool")
        snapshot = correction()
        snapshot["log"][0]["text"] = "unrelated.xlsx"
        snapshot["findings"][0]["evidence"][0]["quote"] = "unrelated.xlsx"
        self.assert_unconfirmed(snapshot, "wrong_document")

    def test_t09_cli_reviewed_hash_is_required_and_rechecked(self):
        draft = self.propose()
        path = self.path.with_suffix(".json")
        path.write_text(json.dumps(self.cases), encoding="utf-8")
        command = [sys.executable, str(ROOT / "server.py"), "--db", str(self.path)]
        result = subprocess.check_output(command + ["evaluate", str(draft), str(path)], encoding="utf-8")
        digest = json.loads(result)["diff_hash"]
        self.assertRegex(digest, "^[0-9a-f]{64}$")
        for token in (None, "bad"):
            with self.assertRaisesRegex(ValueError, "accept-diff"):
                self.memory.approve(draft, self.cases, "qa", accept_diff=token)
        edited = deepcopy(self.cases)
        layout(edited)["expect_change"]["reason"] += " (edited)"
        with self.assertRaisesRegex(ValueError, "accept-diff"):
            self.memory.approve(draft, edited, "qa", accept_diff=digest)
        self.assertEqual(self.memory.version()[0], 2)
        result = subprocess.check_output(command + ["approve", str(draft), str(path), "qa",
                                                    "--accept-diff", digest], encoding="utf-8")
        self.assertEqual(json.loads(result)["version"], 3)
        record = self.memory.db.execute("SELECT report FROM drafts WHERE id=?", (draft,)).fetchone()
        self.assertEqual(json.loads(record[0])["diff_hash"], digest)

    def test_hold_diagnoses_preserve_legacy_reasons(self):
        ambiguous = deepcopy(self.original)
        ambiguous["cells"].append(dict(ambiguous["cells"][1], location="評価!M8"))
        invalid = deepcopy(self.original)
        del invalid["cells"][1]["source"]
        for q, reason, diagnosis in (
            (self.original, "missing_measurement", "unmapped_header"),
            (query(None, layout="L2"), "missing_measurement", "missing_input"),
            (query("", layout="L2"), "missing_measurement", "missing_input"),
            (query(""), "invalid_input", "missing_input"),
            (ambiguous, "missing_measurement", "ambiguous_input"),
            (invalid, "missing_measurement", "invalid_input"),
            (query(unit="mm", layout="L2"), "missing_measurement", "invalid_input"),
            (query(line=""), "missing_scope", "missing_scope"),
            (query(line="OLD"), "no_rule", "no_rule"),
        ):
            with self.subTest(reason=reason, diagnosis=diagnosis):
                answer = self.memory.check(q)
                self.assertEqual((answer["result"], answer["reason"]), ("UNKNOWN", reason))
                self.assertEqual(answer["diagnosis"], diagnosis)

    def test_legacy_impact_recomputes_diagnosis_without_rewriting_history(self):
        for q in (self.original, query(None)):
            answer = decide(self.memory.version()[1], q)
            del answer["diagnosis"]
            with self.memory.db:
                self.memory.db.execute(
                    "INSERT INTO decisions(version,request,response) VALUES(2,?,?)",
                    (json.dumps(q), json.dumps(dict(answer, version=2))))
        draft = self.propose()
        digest = self.memory.evaluate(draft, self.cases)["diff_hash"]
        self.memory.approve(draft, self.cases, "qa", accept_diff=digest)
        changed, = self.memory.impact()
        self.assertEqual(changed["before"]["diagnosis"], "unmapped_header")
        for row in self.memory.db.execute("SELECT response FROM decisions"):
            self.assertNotIn("diagnosis", json.loads(row[0]))

    def test_existing_design_role_cannot_be_replaced(self):
        edit = dict(read(EX / "2_patch.json"), layout="L2", role="design")
        draft = self.memory.propose(edit)["draft"]
        self.memory.approve(draft, self.previous, "qa")
        draft = self.propose()
        report = self.memory.evaluate(draft, self.cases)
        self.assertFalse(report["passed"])
        self.assertEqual(report["changed_expectations"][0]["code"], "binding_conflict")

    def test_previously_selected_binding_cannot_silently_change_evidence(self):
        snapshot = correction()
        self.memory.import_review(snapshot)
        edit = dict(read(EX / "2_patch.json"), finding_id="demo4:1",
                    source="new.xlsx", revision="L2")
        draft = self.memory.propose(edit)["draft"]
        report = self.memory.evaluate(draft, self.previous)
        self.assertTrue(all(t["correct"] for t in report["tests"]))
        self.assertFalse(report["passed"])
        self.assertIn("binding_conflict", report["errors"])

    def test_invalid_ambiguous_or_empty_input_cannot_be_relabelled(self):
        self.memory.import_review(read(EX / "3_review.json"))
        draft = self.memory.propose(read(EX / "3_patch.json"))["draft"]
        cases = read(EX / "3_suite.json")
        ambiguous = query(layout="L2")
        ambiguous["cells"].append(dict(ambiguous["cells"][1], location="評価!H8"))
        for name, q in (("empty", query("", layout="L2")), ("multiple", ambiguous),
                        ("invalid", query(unit="mm", layout="L2"))):
            cases.append(case(name, q, "UNKNOWN", "B", "missing_measurement"))
        self.memory.approve(draft, cases, "qa")
        draft = self.propose()
        layout(cases).update(layout(self.cases))
        for row in cases[-3:]:
            row["expect_change"] = CHANGE
            row["expect"]["reason"] = ("ambiguous_measurement" if row["name"] == "multiple"
                                       else "invalid_input")
        report = self.memory.evaluate(draft, cases)
        self.assertTrue(all(t["correct"] for t in report["tests"]))
        self.assertFalse(report["passed"])
        self.assertEqual({c["code"] for c in report["changed_expectations"] if not c["allowed"]},
                         {"missing_input", "ambiguous_input", "invalid_input"})

    def test_resolved_ng_and_rule_update_keep_old_decisions(self):
        other = query("199", "2026-05-31", layout="L2")
        self.memory.import_review(read(EX / "3_review.json"))
        draft = self.memory.propose(read(EX / "3_patch.json"))["draft"]
        cases = read(EX / "3_suite.json")
        cases.append(case("low L2", other, "UNKNOWN", "A", "missing_measurement"))
        self.memory.approve(draft, cases, "qa")
        self.memory.check(other)
        draft = self.propose()
        layout(cases).update(layout(self.cases))
        cases[-1] = dict(case("low L2", other, "NG"), expect_change=CHANGE)
        report = self.memory.evaluate(draft, cases)
        self.assertTrue(report["passed"])
        self.memory.approve(draft, cases, "qa", accept_diff=report["diff_hash"])
        self.assertEqual(self.memory.check(other)["margin_nm"], "-1")
        changed, = self.memory.impact()
        self.assertEqual(changed["before"]["result"], "UNKNOWN")
        self.assertEqual(changed["after"]["result"], "NG")

    def test_rule_change_must_actually_select_the_proposed_revision(self):
        self.memory.import_review(read(EX / "3_review.json"))
        draft = self.memory.propose(read(EX / "3_patch.json"))["draft"]
        cases = read(EX / "3_suite.json")
        self.memory.approve(draft, cases, "qa")
        draft = self.memory.propose(dict(read(EX / "1_patch.json"), start="2026-05-01"))["draft"]
        next(t for t in cases if t["name"] == "current")["expect"]["margin_nm"] = "-5"
        report = self.memory.evaluate(draft, cases)
        self.assertTrue(all(t["correct"] for t in report["tests"]))
        self.assertFalse(report["passed"])

    def test_revision_with_known_measurements_needs_numeric_check(self):
        self.memory.import_review(read(EX / "3_review.json"))
        draft = self.memory.propose(dict(read(EX / "3_patch.json"), start="2027-01-01"))["draft"]
        cases = self.previous + [case("only a hold", query(None, day="2027-01-01"),
                                     "UNKNOWN", "B", "missing_measurement")]
        report = self.memory.evaluate(draft, cases)
        self.assertFalse(report["passed"])
        self.assertIn("untested_edit", report["errors"])
        cases.append(case("effective boundary", query("210", day="2027-01-01"), "OK", "B"))
        self.assertTrue(self.memory.evaluate(draft, cases)["passed"])
