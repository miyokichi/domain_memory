"""End-to-end B5 replay with movable, immutable evidence and no scoring inputs."""
from copy import deepcopy
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from handoff import make_packet, replay
from replay_handoff import read

ROOT = Path(__file__).resolve().parents[1]


class DemoTests(unittest.TestCase):
    def test_fixture_mutations_without_reference_or_gold(self):
        from handoff_experiment import run_cases, fixture
        with TemporaryDirectory() as folder:
            base = Path(folder) / "inputs"
            shutil.copytree(ROOT / "v03b_b5/inputs", base)
            results = {row["case"]: row for row in run_cases(base)}
            self.assertEqual(len(results), 24)
            for key, expected in [("P04", "withdrawn"), ("P06", "stale"), ("P23", "shadow_only"),
                                  ("P17", "invalid_packet"), ("P24", "invalid_packet")]:
                self.assertEqual(results[key]["result"], expected)
            with self.assertRaises(ValueError):
                fixture(base, "../outside.json")

    def test_existing_b4_and_revalidation_of_b3_bridge(self):
        from demo_handoff import integrated, branches
        packets = integrated()
        original = replay(packets["original"])["integration"]["pairs"]
        self.assertEqual(len(original), 4)
        self.assertNotIn("S10-1", str(original))
        self.assertEqual(replay(packets["saved_b3"])["integration"]["accepted"], [])
        joined = replay(packets["bridge"])
        self.assertEqual(joined["remaining"], 4)
        self.assertEqual(len(joined["integration"]["meaning_reviews"]), 3)
        data = deepcopy(joined["archive"])
        data["evidence"]["reviews"]["eligibility"][0]["quote"] = "incorrect"
        self.assertIsNone(make_packet(data)["body"]["candidate_id"])
        self.assertIn("eligibility-j1", make_packet(data)["body"]["integration"]["quarantined"])
        scenario = dict(branches())
        self.assertEqual(len(scenario), 18)
        self.assertEqual([len(s["tables"]) for s in scenario["T16"][-1]["body"]["history"]], [4,2,1,0])
        self.assertEqual([k for k,v in scenario.items() if v[-1]["body"]["candidate_id"]],
                         ["T04", "T05", "T06", "T07"])

    def test_fresh_process_replay_and_immutable_outputs(self):
        from demo_handoff import branches, write_once, save_branch, current_sources
        packets = dict(branches())["T16"]
        current = current_sources()["T16"]
        with TemporaryDirectory() as tmp:
            first = Path(tmp) / "initial"
            save_branch(first, packets, current)
            save_branch(first, packets, current)
            with self.assertRaises(FileExistsError):
                write_once(first / "s2.json", "different")
            moved = Path(tmp) / "moved"
            first.rename(moved)
            def call(*args):
                result = subprocess.run([sys.executable, "-X", "utf8", str(ROOT / "replay_handoff.py"),
                                         "s2.json", *args], cwd=moved, capture_output=True)
                return json.loads(result.stdout)
            self.assertEqual(call()["result"], "history_only")
            result = call("--current", "current.json", "--runtime", "runtime.json")
            self.assertEqual(result["result"], "withdrawn")
            self.assertEqual(result["withdrawal"]["confirmation_ids"], ["L-e-T16"])
            self.assertFalse(call("--current", "s2.json", "--runtime", "runtime.json")["can_shadow_eligibility"])
            self.assertFalse(call("--current", "missing", "--runtime", "runtime.json")["can_shadow_eligibility"])
            self.assertEqual(read(moved / "s2.json"), packets[2])
            self.assertFalse(list(moved.rglob("*.sqlite*")))
