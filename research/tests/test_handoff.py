"""Replay and freshness are distinct checks, even on an unchanged packet."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

from handoff import make_packet
from replay_handoff import assess, replay, read
from semantic_transfer import digest

ROOT = Path(__file__).resolve().parents[1]


def timeline(step=2):
    inputs = ROOT / "v03b_b4/inputs"
    def load(name):
        return json.loads((inputs / (name + ".json")).read_text(encoding="utf-8"))
    scenario = json.loads((inputs.parent / "experiments/scenarios.json").read_text(encoding="utf-8"))[15]
    labels = load("initial") + scenario["extra"][:step]
    observations = load("observations")
    return dict(context=dict(mode="synthetic", route="b4", series="trial", branch="one",
                             parent_version="4", parent_sha256=digest("parent"),
                             domain=load("domain"), definitions=load("definitions")),
                observations=observations, confirmations=labels, probes=load("probes"),
                steps=[dict(observations=[o["id"] for o in observations],
                            confirmations=[r["id"] for r in labels[:2+i]]) for i in range(step+1)])


def anchor(data):
    body = make_packet(data)["body"]
    return dict(context=deepcopy(data["context"]), snapshot_id=body["snapshot_id"],
                withdrawals=body["withdrawals"])


class HandoffTests(unittest.TestCase):
    def setUp(self):
        self.source = timeline()
        self.packet = make_packet(self.source)
        self.runtime = anchor(self.source)

    def test_t16_replay_before_and_after_reversal(self):
        older = deepcopy(self.packet)
        now = timeline(3)
        old, new = replay(self.packet), replay(make_packet(now))
        self.assertEqual([len(s["tables"]) for s in new["history"]], [4, 2, 1, 0])
        self.assertEqual(old["candidate_id"], old["analysis"]["hypothesis_ids"]["1010"])
        self.assertEqual(new["history"][-1]["previous"], old["snapshot_id"])
        self.assertEqual(new["withdrawals"], [dict(candidate_id=old["candidate_id"],
                         confirmation_ids=["L-e-T16"], step=3)])
        self.assertNotIn("can_shadow_eligibility", old)
        self.assertEqual(assess(self.packet, self.source, self.runtime)["result"], "shadow_only")
        self.assertEqual(assess(self.packet, now, anchor(now))["result"], "withdrawn")
        self.assertEqual(assess(make_packet(now), now, anchor(now))["result"], "blocked")
        self.assertEqual(self.packet, older)

    def test_support_updates_snapshot_not_hypothesis(self):
        more = deepcopy(self.source)
        more["confirmations"].append(dict(more["confirmations"][0], id="again", evidence="again"))
        more["steps"].append(deepcopy(more["steps"][-1]))
        more["steps"][-1]["confirmations"].append("again")
        fresh = make_packet(more)
        for key in ("snapshot_id", "remaining", "candidate_id"):
            self.assertEqual(fresh["body"][key] == self.packet["body"][key], key != "snapshot_id")
        self.assertEqual(assess(self.packet, more, anchor(more))["result"], "stale")
        self.assertEqual(assess(fresh, more, anchor(more))["result"], "shadow_only")

    def test_current_required_and_rollback_cannot_override_withdrawal(self):
        for current, ctx in ((None, self.runtime), (self.source, None)):
            self.assertEqual(assess(self.packet, current, ctx)["result"], "current_unavailable")
        revoked = anchor(timeline(3))
        self.assertFalse(assess(self.packet, self.source, revoked)["can_shadow_eligibility"])
        self.runtime["withdrawals"] = revoked["withdrawals"]
        self.assertEqual(assess(self.packet, self.source, self.runtime)["result"], "withdrawn")
        now = timeline(3)
        now["steps"].append(now["steps"][-2])
        with self.assertRaises(ValueError):
            make_packet(now)

    def test_independent_branch_and_scope_do_not_revoke(self):
        for key in ("series", "branch", "parent_sha256", "parent_version"):
            other = timeline(3)
            other["context"][key] = digest("different")
            self.assertEqual(assess(self.packet, other, anchor(other))["result"], "context_mismatch")
        self.assertEqual(assess(self.packet, self.source, self.runtime)["result"], "shadow_only")

    def test_recomputed_digest_does_not_grant_permissions_or_change_types(self):
        for key, value in [("permissions", {"publish": True}), ("remaining", True),
                           ("schema", "other"), ("mapping", []), ("candidate_id", "forged")]:
            bad = deepcopy(self.packet)
            bad["body"][key] = value
            bad["digest"] = digest(bad["body"])
            self.assertEqual(assess(bad, self.source, self.runtime)["result"], "invalid_packet")
        for operation in ("select", "decide", "publish", "anything"):
            result = assess(self.packet, self.source, self.runtime, operation)
            self.assertEqual(result["result"], "forbidden_operation")
            self.assertFalse(any(v for k,v in result.items() if k.startswith("can_")))

    def test_reject_modified_evidence_and_b4_rejection_history(self):
        for field in ("rejected", "hypothesis_ids", "positions", "confirmed"):
            bad = deepcopy(self.packet)
            bad["body"]["analysis"][field] = {}
            bad["digest"] = digest(bad["body"])
            self.assertEqual(assess(bad, self.source, self.runtime)["result"], "invalid_packet")
        for section in ("observations", "confirmations", "steps"):
            bad = deepcopy(self.source)
            bad[section].pop()
            with self.assertRaises(ValueError):
                make_packet(bad)

    def test_duplicate_key_unknown_schema_and_ambiguous_ids(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as folder:
            file = Path(folder) / "x"
            file.write_text('{"x":{"a":1,"a":2}}', encoding="utf-8")
            with self.assertRaises(ValueError):
                read(file)
        self.source["observations"].append(self.source["observations"][0])
        with self.assertRaises(ValueError):
            make_packet(self.source)

    def test_input_sets_are_order_independent_but_states_are_not(self):
        permuted = deepcopy(self.source)
        for k in ("observations", "confirmations", "probes"):
            permuted[k].reverse()
        for step in permuted["steps"]:
            step["confirmations"].reverse()
            step["observations"].reverse()
        self.assertEqual(make_packet(permuted), self.packet)
        self.runtime["context"]["domain"]["states"].reverse()
        self.assertEqual(assess(self.packet, self.source, self.runtime)["result"], "context_mismatch")

    def test_blockers_selection_and_unrelated_unknown(self):
        result = assess(self.packet, self.source, self.runtime, flags=["selection_policy_missing"])
        self.assertTrue(result["can_shadow_eligibility"])
        self.assertFalse(result["can_select"])
        for flag in ("possible_set_dependency", "unrecognized"):
            self.assertEqual(assess(self.packet, self.source, self.runtime, flags=[flag])["result"], "blocked")
        for step in (0, 1):
            data = timeline(step)
            self.assertEqual(assess(make_packet(data), data, anchor(data))["result"], "investigate")

    def test_caller_stop_flags_and_latest_evidence_without_earlier_steps(self):
        for flag in ("possible_set_dependency", "unreviewed"):
            runtime = dict(self.runtime, flags=[flag])
            self.assertEqual(assess(self.packet, self.source, runtime)["result"], "blocked")
        now = timeline(3)
        now["steps"] = now["steps"][-1:]
        result = assess(self.packet, now, anchor(now))
        self.assertEqual(result["result"], "withdrawn")
        self.assertEqual(result["withdrawal"]["confirmation_ids"], ["L-e-T16"])

    def test_scope_limits_missing_reference_and_synthetic_mode(self):
        bad = deepcopy(self.source)
        bad["observations"][0]["reference"].pop("note")
        with self.assertRaises(ValueError):
            make_packet(bad)
        bad = deepcopy(self.source)
        bad["context"]["mode"] = "real"
        with self.assertRaises(ValueError):
            make_packet(bad)
        bad = deepcopy(self.source)
        bad["context"]["domain"]["axes"].extend(["u","v"])
        packet = make_packet(bad)
        self.assertEqual(assess(packet, bad, anchor(bad))["result"], "blocked")

    def test_inconsistent_history_and_evidence_after_rehash(self):
        for field in ("history", "withdrawals"):
            bad = deepcopy(self.packet)
            bad["body"][field].append({"step": 98})
            bad["digest"] = digest(bad["body"])
            self.assertEqual(assess(bad, self.source, self.runtime)["result"], "invalid_packet")
        bad = deepcopy(self.packet)
        bad["body"]["archive"]["confirmations"][0]["quote"] = "changed"
        bad["digest"] = digest(bad["body"])
        self.assertEqual(assess(bad, self.source, self.runtime)["result"], "invalid_packet")
