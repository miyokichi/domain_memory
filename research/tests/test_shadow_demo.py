"""End-to-end C3 tests with separate processes and immutable synthetic results."""
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import demo_shadow as demo
import report_shadow as report
from replay_handoff import read
from semantic_transfer import digest, canonical
from shadow_context import B5, ROOT, BRANCHES


class ShadowDemoTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.out = self.root / "run"

    def test_without_lab_gold_db_or_decision_modules(self):
        for name in ("demo_shadow", "shadow_context", "shadow_eligibility", "handoff",
                     "replay_handoff", "eligibility", "eligibility_plan", "eligibility_evidence",
                     "semantic_proposal", "semantic_transfer", "context_diff"):
            shutil.copy(ROOT / (name + ".py"), self.root)
        for name in ("examples/v03a/models.json", "examples/v03c/synthetic.json",
                     "v03c_start/inputs/paired.json"):
            target = self.root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / name, target)
        for name in (*("b4/" + b for b in (*BRANCHES, "T16")), "integration"):
            shutil.copytree(B5 / name, self.root / B5.relative_to(ROOT) / name)
        subprocess.run([sys.executable, "-X", "utf8", "demo_shadow.py", "--output", "run"],
                       cwd=self.root, check=True, capture_output=True)
        self.assertFalse(list(self.root.rglob("*.sqlite*")))
        other = self.root / "again"
        demo.generate(other)
        for f in self.out.iterdir():
            self.assertEqual(f.read_bytes(), (other / f.name).read_bytes())
        self.assertEqual(len(read(self.out / "predictions.json")), 160)
        with self.assertRaises(FileExistsError):
            demo.generate(other)
        for r in read(self.out / "audit.json"):
            self.assertEqual(r["current"], dict(available=False, reason="unsupported_metric", value=None))
            if r["view"] == "Q0":
                self.assertNotIn("delta", r)
            elif r["mapping_index"] is not None:
                self.assertEqual(r["ref"], digest(r["delta"]["evidence"]["note"]))

    def test_missing_current_stops_before_opening_input(self):
        self.assertFalse(demo.generate(self.out, current_root=self.root, inputs=self.root / "absent"))
        self.assertFalse((self.out / "predictions.json").exists())
        self.assertEqual(read(self.out / "gate_results.json")["missing_rows"], 160)

    def test_q0_cannot_access_note_pins_and_q1_rejects_unprojected_parent(self):
        pairs = read(demo.INPUTS)
        pairs[0]["q0"]["scope"]["evidence"] = pairs[0]["q1_delta"]
        inputs = self.root / "in.json"
        inputs.write_text(canonical(pairs), encoding="utf8")
        with patch.object(demo, "predict", wraps=demo.predict) as calls:
            self.assertTrue(demo.generate(self.out, inputs=inputs))
        for call in calls.call_args_list:
            table, q, delta = call.args
            self.assertNotIn("evidence", q["scope"])
            if delta is None:
                self.assertNotIn("note_pins", table)
        for r in read(self.out / "predictions.json"):
            if r["view"] == "Q1" and r["id"] == pairs[0]["q0"]["id"]:
                self.assertEqual(r["reason"], "link_mismatch")

    def test_revoked_during_execution(self):
        latest = self.root / "evidence"
        shutil.copytree(B5, latest)
        head = latest / "b4/T04/runtime.json"
        original = demo.predict

        def revoke(*args):
            if not read(head)["withdrawals"]:
                candidate = read(latest / "b4/T04/s2.json")["body"]["candidate_id"]
                head.write_text(canonical(dict(read(head), withdrawals=[dict(candidate_id=candidate)])),
                                encoding="utf8")
            return original(*args)

        with patch.object(demo, "predict", revoke):
            self.assertFalse(demo.generate(self.out, current_root=latest))
        self.assertFalse((self.out / "predictions.json").exists())
        gates = read(self.out / "gate_results.json")
        self.assertEqual(gates["finish"]["T04"]["result"], "withdrawn")
        self.assertFalse(gates["valid"])

    def test_input_order_and_failures(self):
        inputs = self.root / "pairs.json"
        inputs.write_text(canonical(read(demo.INPUTS)[::-1]), encoding="utf8")
        demo.generate(self.out, inputs=inputs)
        again = self.root / "other"
        demo.generate(again)
        self.assertEqual(read(self.out / "predictions.json"), read(again / "predictions.json"))
        failed = self.root / "failure"
        with patch.object(demo, "predict", side_effect=TimeoutError("slow")):
            demo.generate(failed)
        scores = report.score(failed)
        self.assertEqual((scores["exact"], scores["errors"]), (0, 160))
        self.assertEqual(scores["groups"]["T04/Q0"]["protected"]["numerator"], 0)

    def test_integrity_before_gold_and_contract(self):
        demo.generate(self.out)
        path = self.out / "predictions.json"
        manifest = self.out / "manifest.json"
        rows = read(path)
        for bad in [rows[1:], rows + rows[:1], [dict(rows[0], select=True)] + rows[1:]]:
            path.write_text(canonical(bad), encoding="utf8")
            with self.assertRaisesRegex(ValueError, "hash"):
                report.score(self.out, scoring=self.root / "absent")
            m = dict(read(manifest), predictions_sha256=digest(bad))
            manifest.write_text(canonical(m), encoding="utf8")
            with self.assertRaises(ValueError):
                report.score(self.out)

    def test_independent_scores_and_challenge(self):
        demo.generate(self.out)
        predictions = (self.out / "predictions.json").read_bytes()
        subprocess.run([sys.executable, "-X", "utf8", str(ROOT / "report_shadow.py"),
                        "--output", str(self.out)], check=True, capture_output=True)
        s = read(self.out / "scores.json")
        self.assertEqual((s["exact"], s["errors"]), (160, 0))
        for b, n in zip(BRANCHES, (4, 4, 2, 6)):
            g = s["groups"][b + "/Q1"]
            self.assertEqual(g["counts"]["allowed"], n)
            self.assertEqual(g["holds"]["bad_quote"], ["C16"])
            self.assertEqual(g["holds"]["novel"], ["C09", "C10"])
            self.assertEqual(g["false_allow"], report.ratio(0, 8-n))
            self.assertEqual(g["evidence"], report.ratio(8, 8))
            self.assertEqual(g["current"]["unavailable"], 20)
            self.assertIsNone(g["current"]["regression"])
            self.assertIsNone(s["groups"][b + "/Q0"]["false_allow"]["rate"])
            self.assertEqual(s["contribution"][b]["in_scope"], report.ratio(8, 16))
        alert, = s["alternative"]
        self.assertTrue(alert["conflict"])
        self.assertEqual(alert["confirmation_id"], "synthetic-counterexample-01")
        scoring = self.root / "scoring"
        shutil.copytree(report.SCORING, scoring)
        challenge = scoring / "challenge.json"
        challenge.write_text(canonical([dict(read(challenge)[0], for_T04="allowed")]), encoding="utf8")
        self.assertFalse(report.score(self.out, scoring)["alternative"][0]["conflict"])
        self.assertEqual(predictions, (self.out / "predictions.json").read_bytes())

    def test_misapplication_evidence_and_regression(self):
        truth = dict(result="forbidden", reason=None, source={"cell": "E9"}, note={}, state=["a"])
        wrong = dict(truth, result="allowed")
        missing = dict(truth, source={})
        g = report.metrics([(truth, wrong, truth), (truth, missing, truth)])
        self.assertEqual(g["false_allow"], report.ratio(1, 2))
        self.assertEqual(g["current"]["regression"], 2)
        self.assertEqual(g["evidence"], report.ratio(0, 2))
