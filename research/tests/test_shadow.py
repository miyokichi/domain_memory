"""Phase 3C. Only synthetic handoffs and observations."""
from copy import deepcopy
from pathlib import Path
import unittest
from unittest.mock import patch

from handoff import make_packet
from replay_handoff import read, restore
from semantic_transfer import digest
from shadow_context import B5, BRANCHES, PARENT, SPEC, check, load, exclusions
from shadow_eligibility import project, predict


class GateTests(unittest.TestCase):
    def gate(self, branch="T04", **changes):
        path = B5 / "b4" / branch
        args = dict(packet=read(path / "s2.json"), current=read(path / "current.json"),
                    runtime=read(path / "runtime.json"), parent=read(PARENT)["4"], spec=read(SPEC))
        return check(branch, **(args | changes))

    def test_independent_branches(self):
        results = [self.gate(b) for b in BRANCHES]
        self.assertEqual(len({x["candidate_id"] for x in results}), 4)
        self.assertEqual([x["bits"] for x in results], ["1010", "1001", "1000", "1011"])
        self.assertTrue(all(x["permitted"] and x["result"] == "shadow_only" for x in results))
        wrong = B5 / "b4/T05"
        for kwargs in (dict(current=read(wrong / "current.json")),
                       dict(packet=read(wrong / "s2.json"), current=read(wrong / "current.json"),
                            runtime=read(wrong / "runtime.json"))):
            self.assertFalse(self.gate(**kwargs)["permitted"])

    def test_withdrawn_history_never_runs(self):
        path = B5 / "b4/T16/s2.json"
        self.assertEqual(restore(path)["result"], "history_only")
        result = self.gate("T16")
        self.assertFalse(result["permitted"])
        self.assertEqual(result["result"], "withdrawn")
        self.assertIn("L-e-T16", result["withdrawal"]["confirmation_ids"])

    def test_parent_content_current_and_head(self):
        head = read(B5 / "b4/T04/runtime.json")
        for changes in (dict(parent={}), dict(current=None), dict(runtime=dict(head, snapshot_id="old")),
                        dict(runtime=dict(head, flags=["dependency"]))):
            self.assertFalse(self.gate(**changes)["permitted"])
        self.assertTrue(self.gate(runtime=dict(head, flags=["selection_policy_missing"]))["permitted"])

    def test_new_confirmation_same_candidate_requires_new_snapshot(self):
        now = read(B5 / "b4/T04/current.json")
        label = dict(now["confirmations"][0], id="new", reviewer="second", evidence="independent")
        now["confirmations"].append(label)
        last = now["steps"][-1]
        now["steps"].append(dict(last, confirmations=last["confirmations"] + ["new"]))
        updated = make_packet(now)["body"]
        self.assertEqual(updated["candidate_id"], self.gate()["candidate_id"])
        runtime = dict(read(B5 / "b4/T04/runtime.json"), snapshot_id=updated["snapshot_id"])
        self.assertEqual(self.gate(current=now, runtime=runtime)["result"], "stale")

    def test_only_shadow(self):
        for operation in ("select", "decide", "approve", "publish"):
            self.assertEqual(self.gate(operation=operation)["result"], "forbidden_operation")
        for key in ("can_publish", "can_select", "can_decide"):
            with patch("shadow_context.assess", return_value=self.gate() | {key: True}):
                self.assertFalse(self.gate()["permitted"])

    def test_synthetic_axis_subject_must_match_frozen_definition(self):
        spec = read(SPEC)
        spec["axes"]["X1"]["subject"] = "別対象"
        self.assertFalse(self.gate(spec=spec)["permitted"])

    def test_integrations_excluded(self):
        stops = exclusions(B5)
        self.assertEqual([stops[k]["count"] for k in ("original", "saved_b3", "bridge")], [4, 8, 3])
        self.assertEqual(stops["bridge"]["remaining"], 4)
        self.assertTrue(all(s["result"] == "investigate" and s["missing"] for s in stops.values()))


class ObservationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.gate, cls.table = load("T04")
        cls.cases = {p["q0"]["id"]: p for p in read(Path("v03c_start/inputs/paired.json"))}

    def pair(self, oid="C01"):
        p = deepcopy(self.cases[oid])
        return p["q0"], p["q1_delta"]

    def result(self, q, delta=None):
        return predict(self.table, project(q), delta)[0]

    def test_input_projection_and_parent(self):
        q, d = self.pair()
        self.assertEqual(project(dict(q, evidence=d, gold=True)), q)
        self.assertEqual(self.result(q)["reason"], "no_context")
        self.assertEqual(self.result(dict(q, value=2), d)["reason"], "link_mismatch")
        self.assertEqual(self.result(q, dict(d, value=2))["result"], "unknown")

    def test_value_order_and_alias_invariance(self):
        for key, value in (("C08", 205), ("C02", 999), ("C01", 0)):
            q, d = self.pair(key)
            q.update(id="alias", value=value)
            d["parent_sha256"] = digest(q)
            self.assertEqual(self.result(q, d)["result"], "forbidden" if key == "C02" else "allowed")

    def test_scope_first_and_incomplete(self):
        for field in ("purpose", "rule", "revision", "aggregation_population", "aggregation_window"):
            q, d = self.pair()
            q["scope"][field] = "other"
            self.assertEqual(self.result(q, d)["result"], "out_of_scope")
            self.assertEqual(self.result(q)["result"], "out_of_scope")
            del q["scope"][field]
            d["parent_sha256"] = digest(q)
            self.assertEqual(self.result(q, d)["result"], "unknown")
        q, d = self.pair()
        q["unit"] = "other"
        d["parent_sha256"] = digest(q)
        self.assertNotEqual(self.result(q, d)["result"], "allowed")

    def test_note_link_and_definition(self):
        for key in ("cell", "revision", "sheet", "document", "target"):
            q, d = self.pair()
            d["evidence"]["note"][key] = "Z99"
            self.assertEqual(self.result(q, d)["result"], "unknown")
        for key in ("review", "definition_sha256", "coordinate"):
            q, d = self.pair()
            d["evidence"][key] = "other"
            self.assertEqual(self.result(q, d)["result"], "unknown")

    def test_unverified_axis_override_or_changed_text(self):
        q, d = self.pair()
        table = deepcopy(self.table)
        table["axes"]["X1"]["coordinate"] = "other"
        self.assertEqual(predict(table, q, d)[0]["result"], "unknown")
        d["evidence"]["text"] += "別の測定に関する注記"
        self.assertEqual(self.result(q, d)["result"], "unknown")

    def test_abstention_reasons_and_citations(self):
        reasons = ["novel", "novel", "missing_attribute", "missing_attribute",
                   "link_mismatch", "revision_mismatch", "unverified", "bad_quote"]
        for n, reason in enumerate(reasons, 9):
            row = self.result(*self.pair(f"C{n:02}"))
            self.assertEqual((row["result"], row["reason"], row["state"], row["note"]),
                             ("unknown", reason, None, None))
        for a in (-1, True, 8.0, 500):
            q, d = self.pair()
            d["evidence"]["features"]["X1"]["span"][0] = a
            self.assertEqual(self.result(q, d)["reason"], "bad_quote")

    def test_validator_failure_not_missing_evidence(self):
        with patch("shadow_eligibility.compare", side_effect=TimeoutError("slow")):
            with self.assertRaises(TimeoutError):
                self.result(*self.pair())
