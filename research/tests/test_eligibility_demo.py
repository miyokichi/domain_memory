"""B4 end-to-end runs without lab.py or any answer files."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]


class InvestigationDemoTests(unittest.TestCase):
    def test_driver_without_scorer_reference_or_db(self):
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            for file in ("demo_eligibility.py", "eligibility.py", "eligibility_plan.py",
                         "eligibility_evidence.py", "context_diff.py", "semantic_transfer.py",
                         "semantic_proposal.py", "results/v03b/b3/fixed/predictions.json",
                         "results/v03b/b3/confirmed.json", "examples/v03b/b3/manifest.json"):
                (base / file).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / file, base / file)
            for folder in ("v03b_b4/inputs", "v03b_b4/experiments", "examples/v03b/b4",
                           "results/v03b/b3/definitions", "v03b_b3/inputs"):
                shutil.copytree(ROOT / folder, base / folder)

            def run():
                subprocess.run([sys.executable, "-X", "utf8", "demo_eligibility.py"], cwd=base,
                               check=True, stdout=subprocess.PIPE)
                return {p.name: p.read_bytes() for p in (base / "results/v03b/b4").iterdir()}
            files = run()
            self.assertEqual(files, run())
            self.assertFalse(list(base.rglob("*.sqlite*")))
            self.assertEqual(len(json.loads(files["predictions.json"])), 18)
            report = json.loads(files["investigation.json"])
            self.assertEqual(len(report["original_pairs"]), 4)
            self.assertNotIn("S10-1", str(report["original_pairs"]))
            self.assertEqual(report["saved_b3"]["accepted"], [])
            self.assertEqual(len(report["synthetic_bridge"]["accepted"]), 3)
            self.assertTrue(files["comparison.md"])

    def test_incoming_evidence_reconsidered_only_after_arrival(self):
        from demo_eligibility import scenarios
        report = {r["case"]: r for r in scenarios()}
        steps = report["T16"]["history"]
        self.assertEqual([len(r["tables"]) for r in steps], [4, 2, 1, 0])
        self.assertEqual(steps[-2]["tables"], ["1010"])
        self.assertEqual(steps[-1]["withdrawn"], steps[-2]["hypothesis_ids"])
        self.assertEqual(report["T08"]["result"]["first"], "d")
        self.assertEqual(report["T08"]["result"]["ranked"][0]["avoid_reviewers"], ["synthetic"])
        self.assertEqual(report["T15"]["result"]["tables"], report["T01"]["result"]["tables"])
        self.assertEqual(report["T12"]["result"]["uncovered_states"], [2, 3])
        for name in ("T04", "T05", "T06", "T07"):
            self.assertEqual(report[name]["result"]["action"], "candidate_only")
