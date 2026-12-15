"""Revalidate actual B3 output and an independent synthetic bridge."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

from eligibility_evidence import join_b3
from semantic_transfer import freeze, run_transfer

ROOT = Path(__file__).resolve().parents[1]


def read(file):
    return json.loads((ROOT / file).read_text(encoding="utf-8-sig"))


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.frozen = freeze(read("v03b_b4/inputs/definitions.json"))
        self.data = read("examples/v03b/b4/bridge.json")
        self.records = read("examples/v03b/b4/bridge_reviews.json")
        self.transfer = run_transfer(self.frozen, self.data["items"], self.data["links"],
                                     lambda key: lambda prompt: self.data["responses"][key])

    def join(self):
        return join_b3(self.frozen, self.transfer, self.data["items"], self.data["links"],
                       self.data["domain"], self.records, self.data["probes"])

    def test_validated_b3_and_unanswered_third_observation(self):
        self.assertEqual(self.transfer["errors"], [])
        before = deepcopy(self.transfer)
        result = self.join()
        self.assertEqual(result["accepted"], ["j1", "j2", "j3"])
        self.assertEqual(len(result["comparison"]["tables"]), 4)
        self.assertEqual(result["comparison"]["first"], "verify-other")
        self.assertEqual(result["comparison"]["unanswered"], ["j3"])
        self.assertEqual(before, self.transfer)

    def test_actual_saved_b3_without_assuming_a_scope_or_answers(self):
        result = join_b3(self.frozen, read("results/v03b/b3/fixed/predictions.json"),
                         read("v03b_b3/inputs/transfer.json")["items"],
                         read("v03b_b3/inputs/references.json")["links"])
        self.assertEqual(result["known"], ["u01", "u16"])
        self.assertEqual(result["accepted"], [])
        self.assertIsNone(result["comparison"])
        self.assertIn("missing_aggregation_population", result["excluded"]["u01"])
        self.assertIn("novel", result["excluded"]["u08"])
        self.assertIn("unknown", result["excluded"]["u05"])

    def test_swapping_quotes_or_changing_reference_rejects_target(self):
        first = self.transfer["rows"][0]
        first["source"]["quote"] = self.transfer["rows"][2]["source"]["quote"]
        self.assertIn("source_mismatch", self.join()["excluded"]["j1"])
        self.assertNotIn("j1", self.join()["accepted"])
        self.data["links"][1]["revision"] = "wrong"
        self.assertIn("source_mismatch", self.join()["excluded"]["j2"])

    def test_wrong_definition_version_or_hash_and_processing_error(self):
        self.transfer["errors"].append(dict(obs="j1", error="TimeoutError"))
        self.assertIn("processing_error", self.join()["excluded"]["j1"])
        self.transfer["version"] = "changed"
        self.assertIn("definition_version", self.join()["excluded"]["j2"])
        self.transfer["definition_sha256"] = "changed"
        self.assertIn("definition_hash", self.join()["excluded"]["j3"])

    def test_reuse_of_meaning_review_or_forged_quote_is_rejected(self):
        for field, bad in [("quote", "偽"), ("reviewer", "他"), ("evidence", "proof-meaning-j1"),
                           ("eligibility", "forbidden"), ("obs", "j2")]:
            original = deepcopy(self.records)
            self.records["eligibility"][0][field] = bad
            r = self.join()
            self.assertIn("eligibility-j1", r["quarantined"])
            self.assertEqual(r["comparison"]["action"], "no_confirmed_contrast")
            self.records = original

    def test_meaning_scope_and_target_are_required(self):
        self.records["meaning"].pop()
        self.assertIn("meaning_unverified", self.join()["excluded"]["j3"])
        self.data["domain"]["axis_context"]["X1"]["subject"] = "other"
        self.assertIn("target_mismatch", self.join()["excluded"]["j1"])
        self.data["domain"]["scope"].pop("aggregation_population")
        self.assertIn("missing_aggregation_population", self.join()["excluded"]["j2"])

    def test_different_rule_and_wrong_kind_of_proof(self):
        self.records["proofs"][0]["kind"] = "eligibility"
        self.assertNotIn("j1", self.join()["accepted"])
        self.data["domain"]["scope"]["revision"] = "3"
        self.assertFalse(self.join()["accepted"])

    def test_proof_location_must_be_independent_of_meaning_and_observation(self):
        p, q = self.records["proofs"][:2]
        q["source"] = p["source"]
        self.assertIn("eligibility-j1", self.join()["quarantined"])
        q.update(source="合成j1", location="測定!A4")
        self.assertIn("eligibility-j1", self.join()["quarantined"])

    def test_disputed_meaning_and_unreachable_state_are_withheld(self):
        review = dict(self.records["meaning"][0], id="other", evidence="other-proof",
                      meaning_confirmed=False)
        proof = dict(self.records["proofs"][0], id="other-proof", confirmation_id="other",
                     meaning_confirmed=False, location="other")
        self.records["meaning"].append(review)
        self.records["proofs"].append(proof)
        self.assertIn("meaning_disputed", self.join()["excluded"]["j1"])
        self.data["domain"]["states"].pop(2)
        self.assertIn("outside_domain", self.join()["excluded"]["j3"])

    def test_unknown_axis_and_no_clamping_novel_or_invalid_values(self):
        self.data["domain"]["axes"][0] = "not-registered"
        self.assertIn("unknown_axis", self.join()["excluded"]["j1"])
        self.transfer["rows"][0]["span"] = [3, 5, "誤引用"]
        self.assertIn("invalid_feature", self.join()["excluded"]["j1"])

    def test_missing_confirmation_and_proof_ids_are_quarantined(self):
        self.records["eligibility"][0].pop("id")
        self.records["proofs"][3].pop("id")
        result = self.join()
        self.assertEqual(result["comparison"]["action"], "no_confirmed_contrast")
        self.assertIn("missing_review_id", result["quarantined"].values())
        self.assertIn("missing_proof_id", result["quarantined"].values())

    def test_source_metadata_is_rechecked_and_scope_claims_cannot_override_proof(self):
        self.data["items"][0]["revision"] = "wrong"
        self.assertIn("source_mismatch", self.join()["excluded"]["j1"])
        self.records["eligibility"][1]["domain_sha256"] = "stale"
        self.assertIn("eligibility-j2", self.join()["quarantined"])
