"""Finite-domain B4 tests. No reference implementation or answer key."""
from copy import deepcopy
from itertools import product
import json
from pathlib import Path
import unittest

from eligibility import compare
from semantic_transfer import digest

ROOT = Path(__file__).resolve().parents[1]


def load(name):
    return json.loads((ROOT / "v03b_b4/inputs" / (name + ".json")).read_text(encoding="utf-8"))


def reply(domain, observation, value, name, **extra):
    return dict(id=name, obs=observation["id"], domain_sha256=digest(domain),
                observation_sha256=digest(observation), eligibility=value, reviewer="witness",
                evidence="record-" + name, quote="独立確認 " + name, **extra)


def arbitrary(n):
    axes = [f"axis-{i}" for i in range(n)]
    defs = dict(version="other", definitions=[
        dict(load("definitions")["definitions"][0], temporary_id=k, proposed_name=k,
             vocabulary=["雪", "雨"]) for k in axes])
    states = [list(s) for s in product("雪雨", repeat=n)]
    domain = dict(load("domain"), definition_version="other", definition_sha256=digest(defs),
                  axes=axes, states=states)
    observations, probes = [], []
    for i, state in enumerate(states):
        name = str(i)
        features = {axis: dict(status="known", value=v, span=[j, j+1, v])
                    for j, (axis, v) in enumerate(zip(axes, state))}
        ref = dict(load("observations")[0]["reference"], document="sheet-" + name)
        observations.append(dict(id=name, domain_sha256=digest(domain), features=features,
                                 text="".join(state), reference=ref))
        probes.append(dict(id=name, obs=[name], cost=1))
    evidence = [reply(domain, observations[0], "allowed", "yes"),
                reply(domain, observations[1], "forbidden", "no")]
    return [defs, domain, observations, evidence, probes]


class EligibilityTests(unittest.TestCase):
    def setUp(self):
        self.args = [load(k) for k in ("definitions", "domain", "observations", "initial", "probes")]
        self.defs, self.domain, self.obs, self.labels, self.probes = self.args

    def test_initial_hypotheses_audit_and_two_cost_objectives(self):
        r = compare(*self.args)
        self.assertEqual(r["tables"], ["1000", "1001", "1010", "1011"])
        self.assertEqual(r["rejected"]["0100"], ["L-a", "L-b"])
        self.assertEqual(r["first"], "c")
        self.assertEqual([p["separated"] for p in r["ranked"]], [4, 4, 6])
        self.assertEqual(r["ranked"][0]["groups"], {"0": 2, "1": 2})
        self.assertEqual(r["ranked"][0]["efficiency"], "4/3")
        self.assertEqual(r["full_plan"], dict(probes=["cd"], cost=5, individual_decisions=2))
        self.assertEqual(r["repeat_probes"], ["e", "f"])
        self.assertIn("条件付き", r["ranked"][0]["question"])
        self.assertEqual(r["counts"]["sent"], 0)
        self.assertEqual(r["excluded"], {"g": {"X1": "novel"}, "h": {"X2": "unknown"}})

    def test_arbitrary_axes_stable_ids_and_limit(self):
        for n, count in [(1, 1), (2, 4), (3, 64)]:
            args = arbitrary(n)
            r = compare(*args)
            self.assertEqual(len(r["tables"]), count)
            self.assertEqual(r["full_plan"]["cost"], 2**n - 2)
            self.assertEqual(len(r["rejected"]) + count, 2**(2**n))
        self.assertEqual(compare(*arbitrary(4))["action"], "search_limit")
        self.assertNotEqual(compare(*arbitrary(2))["hypothesis_ids"], compare(*self.args)["hypothesis_ids"])

    def test_only_declared_states_and_no_extra_combinations(self):
        args = arbitrary(2)
        args[1]["states"].pop()
        for o in args[2]:
            o["domain_sha256"] = digest(args[1])
        args[3] = [reply(args[1], o, l["eligibility"], l["id"]) for o, l in zip(args[2], args[3])]
        r = compare(*args)
        self.assertEqual(r["tables"], ["100", "101"])
        self.assertEqual(r["excluded"]["3"]["state"], "outside_domain")

    def test_reordered_and_repeated_evidence_not_votes(self):
        before = compare(*self.args)
        for records in self.args[2:]:
            records.reverse()
        self.labels.append(deepcopy(self.labels[0]))
        self.assertEqual(before, compare(*self.args))
        self.labels.append(reply(self.domain, self.obs[-1], "allowed", "again"))
        self.assertEqual(compare(*self.args)["counts"]["answered_observations"], 2)

    def test_tie_cost_and_incomplete_plan(self):
        self.probes[2]["cost"] = 4
        self.assertEqual(compare(*self.args)["first"], "cd")
        self.probes[:] = self.probes[:1]
        r = compare(*self.args)
        self.assertIsNone(r["full_plan"])
        self.assertEqual(r["uncovered_states"], [3])
        self.probes.clear()
        r = compare(*self.args)
        self.assertEqual(r["action"], "seek_new_source")
        self.assertTrue(r["investigation"])

    def test_invalid_and_duplicate_questions(self):
        for cost in (-1, 0, True, None, 1.2):
            with self.assertRaises(ValueError):
                compare(*self.args[:-1], [dict(self.probes[0], cost=cost)])
        for probe in (self.probes[0], dict(id="new", obs=["c", "c"], cost=1)):
            with self.assertRaises(ValueError):
                compare(*self.args[:-1], self.probes + [probe])

    def test_no_contrast_or_changed_scope_definition_and_bad_records(self):
        self.labels.pop()
        self.assertEqual(compare(*self.args)["action"], "no_confirmed_contrast")
        self.domain["scope"]["revision"] = "next"
        r = compare(*self.args)
        self.assertEqual(r["tables"], [])
        self.assertEqual(r["excluded"]["a"]["scope"], "domain_mismatch")
        self.defs["definitions"][0]["subject"] = "different"
        with self.assertRaises(ValueError):
            compare(*self.args)

    def test_quarantine_bad_references_and_unverified_responses(self):
        self.obs[2]["text"] = "forged"
        self.labels.append(dict(self.labels[0], id="wrong", reviewer=""))
        r = compare(*self.args)
        self.assertEqual(r["first"], "d")
        self.assertIn("wrong", r["ignored"])
        self.assertEqual(r["excluded"]["c"]["X1"], "invalid_citation")

    def test_partial_answers_and_no_repeated_request(self):
        self.labels.extend([reply(self.domain, self.obs[2], "allowed", "positive"),
                            reply(self.domain, self.obs[3], "conditional", "incomplete")])
        r = compare(*self.args)
        self.assertEqual(r["tables"], ["1010", "1011"])
        self.assertEqual(r["first"], "d")
        self.assertEqual(r["ranked"][0]["avoid_reviewers"], ["witness"])
        self.assertIn("conditional", r["ignored"].values())
        self.assertEqual(r["full_plan"]["cost"], 3)

    def test_single_candidate_is_retracted_by_later_counterexample(self):
        self.labels.extend([reply(self.domain, self.obs[2], "allowed", "yes"),
                            reply(self.domain, self.obs[3], "forbidden", "no")])
        r = compare(*self.args)
        self.assertEqual((r["action"], r["tables"]), ("candidate_only", ["1010"]))
        self.labels.append(reply(self.domain, self.obs[4], "forbidden", "reverse"))
        after = compare(*self.args)
        self.assertEqual(after["action"], "missing_dimension_or_conflict")
        self.assertEqual(after["tables"], [])
        self.assertIn("reverse", after["rejected"]["1010"])

    def test_same_observation_conflict_and_set_dependency(self):
        self.labels.append(reply(self.domain, self.obs[0], "forbidden", "negative"))
        self.assertEqual(compare(*self.args)["action"], "evidence_conflict")
        self.labels[0]["candidate_set"] = ["a"]
        self.labels[-1]["candidate_set"] = ["a", "b"]
        self.assertEqual(compare(*self.args)["action"], "possible_set_dependency")

    def test_same_case_selection_policy_is_separate(self):
        self.labels.append(reply(self.domain, self.obs[2], "allowed", "other", case_id="group"))
        self.assertFalse(compare(*self.args)["selection_policy_missing"])
        self.labels[0]["case_id"] = "group"
        r = compare(*self.args)
        self.assertEqual(r["selection_policy_missing"], {"group": ["a", "c"]})
        self.assertEqual(r["tables"], ["1010", "1011"])

    def test_unknown_answer_redirects_and_excluded_features_have_actions(self):
        self.labels.append(reply(self.domain, self.obs[2], "unknown", "unclear"))
        self.probes[0]["reviewer"] = "witness"
        r = compare(*self.args)
        self.assertEqual(r["excluded_probes"]["c"], "seek_different_source")
        self.assertEqual(r["first"], "d")
        self.assertEqual(r["feature_actions"]["g"]["X1"], "review_vocabulary")
        self.assertEqual(r["feature_actions"]["h"]["X2"], "obtain_context")
        self.obs[-1]["features"]["X2"]["status"] = "error"
        self.assertEqual(compare(*self.args)["feature_actions"]["h"]["X2"], "retry_extraction")

    def test_evidence_id_cannot_be_reassigned_to_another_answer(self):
        self.labels.append(dict(self.labels[0], id="reused", eligibility="forbidden"))
        result = compare(*self.args)
        self.assertEqual(result["action"], "no_confirmed_contrast")
        self.assertEqual(result["ignored"]["reused"], "conflicting_evidence_id")

    def test_non_greedy_total_cost_and_same_source_repeat(self):
        args = arbitrary(3)
        args[-1] = [dict(id="fast", obs=["2","3","4","5"], cost=3),
                    dict(id="one", obs=["2","3","6"], cost=3),
                    dict(id="two", obs=["4","5","7"], cost=3)]
        result = compare(*args)
        self.assertEqual(result["first"], "fast")
        self.assertEqual(result["full_plan"]["probes"], ["one", "two"])
        self.assertEqual(result["full_plan"]["cost"], 6)

    def test_malformed_feature_and_missing_label_id_do_not_stop_other_observations(self):
        self.obs[2]["features"]["X2"] = None
        self.obs[4]["reference"] = None
        self.labels.append(dict(self.labels[0], id=None))
        result = compare(*self.args)
        self.assertEqual(result["first"], "d")
        self.assertIn("missing_confirmation_id", result["ignored"].values())
        self.assertIn("c", result["excluded"])
        self.assertIn("e", result["excluded"])
