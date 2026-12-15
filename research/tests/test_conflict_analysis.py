"""Phase 3A compares verified permissions, never evaluation labels."""
from copy import deepcopy
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from conflict_analysis import analyze
from demo import run
from demo_conflicts import (DATA, ROOT, experiment, known_regressions, load, replay,
                            snapshot_diagnose, score_pairs)
from memory import Memory
from server import TOOLS


class ConflictTests(unittest.TestCase):
    def setUp(self):
        self.cases = {case["id"]: case["requests"] for case in load(DATA / "observations.json")}
        self.records = load(DATA / "confirmations.json")
        self.diagnose = snapshot_diagnose(load(DATA / "models.json"))

    def run_case(self, key, records=None):
        observations = replay(self.cases[key], self.diagnose)
        return analyze(observations, self.records if records is None else records)

    def one(self, key, records=None):
        finding, = self.run_case(key, records)["findings"]
        return finding

    def test_a01_same_representation_and_opposite_eligibility(self):
        row = self.one("S01")
        self.assertEqual(row["kind"], "candidate_for_refinement")
        self.assertEqual(row["pair"], ["S01-1", "S01-2"])
        self.assertEqual(row["evidence_ids"], ["e-S01-1", "e-S01-2"])
        self.assertEqual(row["reason"], "same_representation_opposite_eligibility")
        self.assertEqual(row["next_action"], "inspect_source_context")
        self.assertTrue(row["question_if_unresolved"])
        self.assertEqual(row["model_version"], 4)
        self.assertEqual(row["rule_ref"], {"id": "demo1:1", "revision": "A"})
        self.assertEqual(row["scope"]["layout"], "L2")
        self.assertEqual(row["references"][0]["revision"], "r7")

    def test_a02_not_selected_is_not_forbidden(self):
        result = self.run_case("S02")
        other = result["observations"][1]
        self.assertFalse(other["selected"])
        self.assertEqual(other["eligibility"], "unknown")
        self.assertEqual(self.one("S02")["kind"], "insufficient_evidence")
        self.assertEqual(self.one("S01", {})["kind"], "insufficient_evidence")

    def test_a03_multiple_permissions_require_aggregation_review(self):
        row = self.one("S03")
        self.assertEqual(row["kind"], "no_contrast")
        self.assertEqual(row["next_action"], "inspect_aggregation")

    def test_a04_equal_values_still_need_a_distinction(self):
        self.assertEqual(self.one("S04")["kind"], "candidate_for_refinement")

    def test_a05_design_and_measurement(self):
        self.assertEqual(self.one("S05")["kind"], "existing_distinction")

    def test_a06_conflicting_evidence_is_quarantined(self):
        issue = self.one("S06")
        self.assertEqual(issue["kind"], "evidence_conflict")
        self.assertEqual(len(issue["evidence_ids"]), 2)
        findings = self.run_case("S10")["findings"]
        self.assertEqual(len(findings), 2)
        self.assertEqual([f["pair"] for f in findings if f["kind"] == "candidate_for_refinement"],
                         [["S10-2", "S10-3"]])

    def test_a07_rule_stage_purpose_and_layout(self):
        for key in ("S07a", "S07b", "S07c"):
            with self.subTest(key=key):
                self.assertEqual(self.one(key)["kind"], "different_scope")
        other = self.cases["S07b"][1]["query"]
        for key in ("product", "item", "line", "report", "layout"):
            with self.subTest(field=key):
                other["stage"] = "etch"
                old = other[key]
                other[key] = "other"
                self.assertEqual(self.one("S07b")["kind"], "different_scope")
                other[key] = old

    def test_same_rule_on_different_days_and_two_selected_cells(self):
        requests = self.cases["S09"]
        requests[1]["query"]["date"] = "2026-02-01"
        result = self.run_case("S09")
        self.assertTrue(all(obs["selected"] for obs in result["observations"]))
        self.assertEqual(result["findings"][0]["kind"], "candidate_for_refinement")

    def test_a08_missing_or_invalid_data_has_specific_reasons(self):
        self.assertIn("unit", self.one("S08")["missing"])
        for field, value in (("source", ""), ("revision", ""), ("location", ""),
                             ("header", "unmapped"), ("value", "nan")):
            with self.subTest(field=field):
                cell = self.cases["S01"][0]["query"]["cells"][0]
                saved = cell[field]
                cell[field] = value
                row = self.one("S01")
                self.assertEqual(row["kind"], "insufficient_evidence")
                self.assertIn(field, row["missing"])
                cell[field] = saved
        self.cases["S01"][0]["model_version"] = 99
        self.assertIn("model_version", self.one("S01")["missing"])
        self.cases["S09"][0]["model_version"] = 99
        self.assertEqual(self.one("S09")["kind"], "insufficient_evidence")

    def test_unknown_header_is_not_promoted_by_normalization(self):
        cell = self.cases["S01"][0]["query"]["cells"][1]
        cell["header"] = "測定結果 ／ ＣＤ"
        result = self.run_case("S01")
        self.assertEqual(result["observations"][1]["header"], "測定結果 / CD")
        self.assertIn("header", result["findings"][0]["missing"])

    def test_candidate_context_is_retained_but_not_used_to_separate(self):
        before = self.one("S01")
        for cell in self.cases["S01"][0]["query"]["cells"]:
            cell.pop("source_context")
        self.assertEqual(before, self.one("S01"))

    def test_a08_unverified_or_mismatched_proof_is_ignored(self):
        for key, value in (("confirmed", False), ("origin", "llm"), ("text", "altered"),
                           ("reviewer", ""), ("purpose", "other"), ("target", {}),
                           ("rule_ref", {"id": "demo3:1", "revision": "B"})):
            with self.subTest(field=key):
                records = deepcopy(self.records)
                records["evidence"][0][key] = value
                self.assertEqual(self.one("S01", records)["kind"], "insufficient_evidence")

    def test_a09_duplicate_identity_and_distinct_files(self):
        self.assertEqual(self.one("S09")["kind"], "candidate_for_refinement")
        cells = self.cases["S09"][0]["query"]["cells"]
        cells.append(dict(cells[0], id="duplicate"))
        result = self.run_case("S09")
        self.assertEqual(len(result["observations"]), 2)
        self.assertEqual(result["findings"][0]["pair"], ["S09-1", "S09-2"])
        self.assertEqual(len(result["findings"]), 1)
        records = deepcopy(self.records)
        proof = next(e for e in records["evidence"] if e["id"] == "e-S09-1")
        records["evidence"].append(dict(proof, id="duplicate-proof", eligibility="allowed",
                                        text="別の担当者はこのセルを使用可と確認"))
        records["confirmations"].append(dict(id="duplicate-confirmation", observation_id="duplicate",
            evidence_id="duplicate-proof", quote="このセルを使用可と確認", eligibility="allowed",
            purpose=proof["purpose"], rule_ref=proof["rule_ref"]))
        self.assertEqual(self.one("S09", records)["kind"], "evidence_conflict")

    def test_duplicate_across_requests_preserves_both_replay_contexts(self):
        requests = self.cases["S01"]
        extra = deepcopy(requests[0])
        extra["query"]["cells"].pop()
        requests.append(extra)
        result = self.run_case("S01")
        self.assertEqual(len(result["observations"]), 2)
        self.assertEqual(len(result["findings"]), 1)
        self.assertEqual(result["findings"][0]["pair"], ["S01-1", "S01-2"])
        contexts = result["observations"][0]["occurrences"]
        self.assertEqual({item["selected"] for item in contexts}, {True, False})
        requests.reverse()
        self.assertEqual(result, self.run_case("S01"))

    def test_a10_irrelevant_features_do_not_decide(self):
        original = self.one("S01")
        cells = self.cases["S01"][0]["query"]["cells"]
        cells.reverse()
        for i, cell in enumerate(cells):
            cell.update(value=("0.215", "0.191")[i], unit="µm", source=f"changed{i}.xlsx",
                        location=f"別紙!B{20-i}")
            record = next(e for e in self.records["evidence"] if e["id"] == "e-" + cell["id"])
            record["target"].update(source=cell["source"], location=cell["location"])
            confirmation = next(c for c in self.records["confirmations"] if c["observation_id"] == cell["id"])
            record["text"] = f'{cell["source"]} {cell["location"]} {record["eligibility"]}'
            confirmation["quote"] = record["text"]
        self.records["confirmations"].reverse()
        new = self.one("S01")
        for key in ("pair", "kind", "reason", "evidence_ids"):
            self.assertEqual(original[key], new[key])

    def test_a11_scoring_labels_are_invisible_and_loaded_last(self):
        cases = load(ROOT / "examples/v02/phase3/cases.json")
        original = known_regressions(cases, self.diagnose)
        for case in cases:
            case.update(name="fake", usage=["allowed"], expect={"selected": 0, "result": "OK"},
                        candidate_context=["fake"], business_requirement="fake")
            for cell in case["query"]["cells"]:
                cell.update(selected=True, usage="forbidden", source_context="fake", id="fake")
        self.assertEqual(known_regressions(cases, self.diagnose), original)
        for case in cases:
            del case["usage"], case["expect"]
        self.assertEqual(known_regressions(cases, self.diagnose), original)
        sequence = []
        def tracked_load(path):
            sequence.append(path.name)
            return load(path)
        with patch("demo_conflicts.load", tracked_load):
            experiment()
        self.assertEqual(sequence[-1], "gold.json")

    def test_a12_known_cases_only_replay_inputs(self):
        results = known_regressions(load(ROOT / "examples/v02/phase3/cases.json"), self.diagnose)
        self.assertEqual(len(results), 3)
        for case in results:
            self.assertFalse(case["context_available"])
            for item in case["observations"]:
                self.assertEqual((item["result"], item["diagnosis"]), ("UNKNOWN", "ambiguous_input"))
                self.assertEqual(item["eligibility"], "unknown")
            for row in case["findings"]:
                self.assertEqual(row["reason"], "unconfirmed_eligibility")

    def test_a13_replay_is_read_only_including_on_failure(self):
        before = deepcopy((self.cases, self.records))
        self.assertEqual(self.run_case("S01"), self.run_case("S01"))
        self.assertEqual(before, (self.cases, self.records))
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "synthetic.db"
            with closing(Memory(path)) as memory:
                run(memory)
            original = path.read_bytes()
            with closing(Memory(path, readonly=True)) as memory:
                requests = deepcopy(self.cases["S01"])
                requests[0]["model_version"] = 2
                old = replay(requests, memory.diagnose)
                self.assertEqual(old[0]["rule_ref"]["revision"], "A")
                self.assertIsNone(old[0]["binding"])
                unavailable = replay(self.cases["S01"], memory.diagnose)
                self.assertIn("model_version", unavailable[0]["missing"])
                with self.assertRaisesRegex(ValueError, "duplicate record ID"):
                    analyze(old + [dict(old[0], role="design")], self.records)
            self.assertEqual(path.read_bytes(), original)
        self.assertEqual({tool[0] for tool in TOOLS},
                         {"check", "context", "diagnose", "contrast", "suggest_header"})

    def test_pair_scoring_and_empty_denominators(self):
        report = experiment()
        self.assertEqual(report["confirmed"]["score"]["detected"], 4)
        self.assertEqual(report["confirmed"]["score"]["false_positives"], 0)
        self.assertEqual(report["confirmed"]["score"]["missed"], 0)
        self.assertEqual(report["confirmed"]["score"]["classification_mismatches"], [])
        self.assertEqual(report["diagnosis_only"]["score"]["detected"], 0)
        self.assertIsNone(report["diagnosis_only"]["score"]["precision"])
        self.assertIsNone(score_pairs([], {})["recall"])
