"""Offline prediction first, independent grading afterwards."""
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import sys
import unittest
from unittest.mock import patch

from demo_source import ROOT, LITTLE, agent_python
from replay_handoff import read
from semantic_transfer import canonical
from report_source import score
from source_experiment import check_loaded


class ModelTests(unittest.TestCase):
    @patch("source_experiment.http.client.HTTPConnection")
    def test_local_only_no_redirect_or_unlisted_model(self, http):
        response = http.return_value.getresponse.return_value
        response.status = 302
        with self.assertRaises(ValueError):
            check_loaded("fixture", 1234)
        response.status = 200
        response.read.return_value = b'{"data":[{"id":"fixture"}]}'
        with self.assertRaises(ValueError):
            check_loaded("other", 1234)
        check_loaded("fixture", 1234)
        http.assert_called_with("127.0.0.1", 1234, timeout=5)
        http.return_value.request.assert_called_with("GET", "/v1/models")


@unittest.skipUnless(agent_python(LITTLE).exists(), "requires sibling little_agent")
class DemoTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(dir=ROOT)
        self.addCleanup(temp.cleanup)
        self.out = Path(temp.name) / "experiment"

    def generate(self):
        subprocess.run([sys.executable, "-B", "-X", "utf8", "demo_source.py", "--output", str(self.out)],
                       cwd=ROOT, check=True, stdout=subprocess.PIPE)

    def test_grading_and_isolation(self):
        self.generate()
        manifest = read(self.out / "manifest.json")
        self.assertEqual(manifest["before"], manifest["after"])
        self.assertIsNone(manifest["model"])
        self.assertEqual(read(self.out / "run_example.json")["host"], "127.0.0.1")
        self.assertEqual(manifest["agents"]["agent_scripted"]["tool_errors"], 0)
        self.assertFalse((self.out / "scores.json").exists())
        self.assertFalse(list(self.out.rglob("*.sqlite*")))
        self.assertNotIn(str(ROOT), canonical(manifest))
        scores = score(self.out)
        self.assertIsNone(scores["local_llm"])
        self.assertIsNone(scores["agent_local"])
        for mode in ("fixed", "replay", "agent_scripted"):
            self.assertEqual(scores[mode]["matched_total"]["attributes"], [16, 16])
        self.assertEqual(scores["literal"]["matched_total"]["attributes"], [12, 16])
        self.assertEqual(scores["links_only"]["matched_total"]["hold"], [4, 4])
        self.assertEqual(manifest["agents"]["agent_scripted"]["unnecessary"], 0)
        self.assertEqual(manifest["agents"]["agent_scripted"]["reads"], 12)
        self.assertTrue(all(not e["ready"] for e in read(self.out / "requirements.json")))

    def test_changed_predictions_fail_before_scoring(self):
        self.generate()
        (self.out / "fixed.json").write_text("{}", encoding="utf8")
        with self.assertRaisesRegex(ValueError, "hash"):
            score(self.out)
