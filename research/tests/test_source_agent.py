"""Isolated little_agent integration. No imports from its tests or user settings."""
import unittest
from unittest.mock import Mock

from source_reader import inspect_book, initial_inputs
from demo_source import agent_trials, LITTLE, agent_python
from source_agent import Bounded, MeasurementTool


class ToolTests(unittest.TestCase):
    def test_repeated_call_with_new_call_id_stops(self):
        llm = Mock()
        llm.complete.side_effect = [dict(tool_calls=[dict(id=i, name="read_measurement",
                                                     arguments=dict(id="m", cell="s!B2"))]) for i in (1, 2)]
        guarded = Bounded(llm)
        guarded.complete(None, [], None)
        with self.assertRaisesRegex(RuntimeError, "no progress"):
            guarded.complete(None, [], None)
        self.assertEqual(guarded.repeats, 1)

    def test_wrong_target_and_repetition(self):
        q = initial_inputs()[0]
        tool = MeasurementTool(q, None)
        with self.assertRaises(ValueError):
            tool.fetch(id=q["id"], cell="測定結果!E9")
        tool = MeasurementTool(q, None)
        args = dict(id=q["id"], cell=q["cell"])
        self.assertEqual(tool.fetch(**args)["row"], inspect_book(q)["row"])
        with self.assertRaisesRegex(ValueError, "no progress"):
            tool.fetch(**args)
        self.assertEqual(tool.reads, 1)

    @unittest.skipUnless(agent_python(LITTLE).exists(), "requires sibling little_agent")
    def test_real_runtime_and_controls(self):
        runs = agent_trials(LITTLE)
        self.assertEqual(len(runs), 14)
        self.assertEqual([r["row"] for r in runs[:12]], [e["row"] for e in inspect_book()])
        for run in runs:
            self.assertTrue(run["citation_ok"])
            self.assertEqual(run["answer"]["quote"], run["row"]["quote"])
            self.assertFalse(run["autonomous"])
            self.assertEqual(run["questions"], [])
            self.assertEqual(run["repeats"], 0)
            if run["control"]:
                self.assertEqual(run["calls"], 0)
            else:
                self.assertEqual(run["calls"], 1)
                self.assertEqual(run["steps"], 2)
                self.assertNotIn("quote", run["initial"])
                self.assertEqual(run["trace"][0]["tool"], "read_measurement")
                self.assertIn(run["row"]["cell"], run["trace"][0]["text"])
