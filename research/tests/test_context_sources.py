"""B1: evidence boundaries, using the saved 3A output and independent synthetic sheets."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from context_diff import extract
from context_sources import analyze_confirmed, analyze_pair

ROOT = Path(__file__).resolve().parents[1]


def read(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8-sig"))


class ConfirmedTests(unittest.TestCase):
    def setUp(self):
        self.report = read("results/v03a/conflicts.json")
        self.raw = read("examples/v03a/observations.json")
        self.cases = self.report["confirmed"]["cases"]

    def test_only_confirmed_pairs_with_original_context(self):
        rows = analyze_confirmed(self.cases, self.raw)
        self.assertEqual([r["case_id"] for r in rows], ["S01", "S04", "S09", "S10"])
        self.assertEqual(rows[-1]["pair"], ["S10-2", "S10-3"])
        self.assertNotIn("S10-1", json.dumps(rows))
        self.assertEqual(rows[0]["differences"][0]["spans"],
                         {"S01-1": [5, 6, "α"], "S01-2": [5, 6, "β"]})
        for source in rows[0]["sources"]:
            self.assertEqual(source["field"], "source_context")
            self.assertIsNone(source["source_cell"])
            self.assertEqual(source["revision"], "r7")
        for row in rows[1:]:
            self.assertEqual(row["reason"], "missing_context")
            self.assertEqual(row["sources"], [])
            self.assertTrue(row["next_action"])
        self.assertEqual(analyze_confirmed(self.report["diagnosis_only"]["cases"], self.raw), [])
        self.assertEqual(analyze_confirmed(self.report["known_regressions"]["cases"], self.raw), [])

    def test_b04_b05_reversing_labels_and_removing_score(self):
        before = analyze_confirmed(self.cases, self.raw)
        self.report["confirmed"].pop("score")
        for case in self.cases:
            for finding in case["findings"]:
                finding["pair"].reverse()
            for obs in case["observations"]:
                obs.update(selected=not obs["selected"], usage="fake", candidate_context="leak")
                for record in [obs, *obs["confirmations"], *(c["evidence"] for c in obs["confirmations"])]:
                    record["eligibility"] = "allowed" if record["eligibility"] == "forbidden" else "forbidden"
        self.assertEqual(before, analyze_confirmed(self.cases, self.raw))

    def test_only_masked_structural_text_reaches_extractor(self):
        with patch("context_sources.extract", wraps=extract) as spy:
            analyze_confirmed(self.cases, self.raw)
            spy.assert_called_once_with("note", {"a": "欄外注記 α", "b": "欄外注記 β"}, offset=0)

    def test_damaged_proof_is_not_a_link(self):
        record = self.cases[0]["observations"][0]["confirmations"][0]
        for proof in ({}, dict(record["evidence"], confirmed=False)):
            with patch.dict(record, evidence=proof):
                self.assertEqual(analyze_confirmed(self.cases, self.raw)[0]["reason"], "evidence_mismatch")

    def test_incomplete_reference_is_held(self):
        obs = self.cases[0]["observations"][0]
        for key in ("reference", "cell"):
            with patch.dict(obs):
                del obs[key]
                self.assertEqual(analyze_confirmed(self.cases, self.raw)[0]["reason"], "reference_mismatch")
        finding = self.cases[0]["findings"][0]
        finding.pop("references")
        self.assertEqual(analyze_confirmed(self.cases, self.raw)[0]["reason"], "reference_mismatch")

    def test_b06_scope_rule_purpose_and_model_must_agree(self):
        for key in ("purpose", "scope", "rule_ref", "model_version"):
            with self.subTest(key=key):
                obs = self.cases[0]["observations"][0]
                with patch.dict(obs, {key: "foreign"}):
                    self.assertEqual(analyze_confirmed(self.cases, self.raw)[0]["reason"], "scope_mismatch")

    def test_stale_context_or_moved_cell_cannot_be_cited(self):
        cell = self.raw[0]["requests"][0]["query"]["cells"][0]
        for key in ("source_context", "source", "revision", "location", "id"):
            with patch.dict(cell, {key: "changed"}):
                self.assertEqual(analyze_confirmed(self.cases, self.raw)[0]["status"], "insufficient_context")
        proof = self.cases[0]["observations"][0]["confirmations"][0]["evidence"]
        with patch.dict(proof["target"], location="other!A1"):
            self.assertEqual(analyze_confirmed(self.cases, self.raw)[0]["sources"], [])


def sheet():
    doc = dict(document_id="paper", revision="r1", sheet="list", cells={
        "A1": 17, "A2": 22, "B1": "記号はネモ。", "B2": "記号はミラ。"},
        edges=[dict(kind="note", source="B1", targets=["A1"]),
               dict(kind="note", source="B2", targets=["A2"])])
    obs = [dict(id=name, document_id="paper", revision="r1", sheet="list", cell=cell)
           for name, cell in (("left", "A1"), ("right", "A2"))]
    return dict(case_id="trial", observations=obs, documents=[doc])


class SheetTests(unittest.TestCase):
    def setUp(self):
        self.case = sheet()
        self.doc = self.case["documents"][0]

    def hold(self):
        result = analyze_pair(self.case)
        self.assertEqual(result["status"], "insufficient_context")
        self.assertEqual(result["sources"], [])
        self.assertEqual(result["differences"], [])
        self.assertTrue(result["reason"] and result["next_action"])

    def test_b02_equal_swapped_values_order_and_scoring_hints(self):
        before = analyze_pair(self.case)
        self.assertEqual(before["status"], "contrast")
        self.case.update(usage=["allowed", "forbidden"], expected="leak", business_requirement="leak")
        self.case["observations"].reverse()
        self.case["observations"][0].update(selected=True, candidate_context="leak")
        self.doc["edges"].reverse()
        for values in ((22, 17), (12, 12)):
            self.doc["cells"].update(zip(("A1", "A2"), values))
            self.assertEqual(analyze_pair(self.case), before)

    def test_b03_nearby_unlinked_one_sided_or_shared(self):
        self.doc["edges"].pop()
        self.hold()
        self.doc["edges"][0]["targets"].append("A2")
        self.hold()
        self.doc["edges"].clear()
        self.hold()

    def test_b03_b12_unknown_style_or_decision_edges(self):
        for kind in ("style", "decision_log", "other", "unit"):
            for edge in self.doc["edges"]:
                edge["kind"] = kind
            self.hold()

    def test_b03_missing_quote_ambiguous_link_and_duplicate_document(self):
        with patch.dict(self.doc["cells"], B1=" "):
            self.hold()
        with patch.dict(self.doc, edges=self.doc["edges"] + [dict(kind="note", source="B2", targets=["A1"])]):
            self.hold()
        self.case["documents"].append(self.doc)
        self.hold()

    def test_exact_revision_sheet_document_and_target(self):
        for key in ("revision", "sheet", "document_id", "cell"):
            with patch.dict(self.case["observations"][0], {key: "wrong"}):
                self.hold()

    def test_multiple_structural_fields_keep_unique_slots(self):
        self.doc["cells"].update(C1="あ", C2="い")
        for i in ("1", "2"):
            self.doc["edges"].append(dict(kind="row_label", source="C"+i, targets=["A"+i]))
        result = analyze_pair(self.case)
        self.assertEqual([d["id"] for d in result["differences"]], ["X1", "X2"])
        self.assertEqual(result["templates"], {"note": "記号は〈X1〉。", "row_label": "〈X2〉"})

    def test_repeated_source_links_cannot_become_individual_evidence(self):
        self.doc["edges"].append(dict(kind="note", source="B1", targets=["A2"]))
        self.hold()

    def test_conflicting_edge_roles_or_incomplete_sheet(self):
        for kind in ("decision_log", "style"):
            extra = dict(kind=kind, source="B2", targets=["A2"])
            with patch.dict(self.doc, edges=self.doc["edges"] + [extra]):
                self.hold()
        self.doc.pop("edges")
        self.hold()

    def test_displaced_source_and_version_specific_reason(self):
        self.case["observations"][0]["revision"] = "r2"
        self.assertEqual(analyze_pair(self.case)["reason"], "revision_mismatch")
        self.doc["revision"] = "r2"
        self.case["observations"][1]["revision"] = "r2"
        self.doc["cells"]["Z99"] = self.doc["cells"].pop("B1")
        self.doc["edges"][0]["source"] = "Z99"
        result = analyze_pair(self.case)
        source, = [r for r in result["sources"] if r["observation_id"] == "left"]
        self.assertEqual(source["source_cell"], "Z99")
        self.assertEqual(result["differences"][0]["spans"]["left"][2], "ネモ")

    def test_independent_sheets_all_sources_round_trip(self):
        cases = read("v03b_start/inputs/context_pairs.json")["cases"]
        self.assertEqual(len(cases), 14)
        for case in cases:
            with self.subTest(case=case["case_id"]):
                result = analyze_pair(case)
                for source in result["sources"]:
                    doc, = [d for d in case["documents"] if all(
                        d[k] == source[k] for k in ("document_id", "revision", "sheet"))]
                    text = doc["cells"][source["source_cell"]]
                    self.assertEqual(text, source["quote"])
                    for diff in result["differences"]:
                        a, b, value = diff["spans"][source["observation_id"]]
                        self.assertEqual(text[a:b], value)


class DemoTests(unittest.TestCase):
    def test_b05_standalone_extraction_without_scorer_or_gold(self):
        with TemporaryDirectory() as folder:
            path = Path(folder)
            for name in ("demo_context.py", "context_sources.py", "context_diff.py"):
                (path / name).write_bytes((ROOT / name).read_bytes())
            payload = read("v03b_start/inputs/context_pairs.json")
            predictions = []
            for hints in ({}, {"score": 0, "expected": "fake", "usage": ["leak"]}):
                for case in payload["cases"]:
                    case.update(hints)
                (path / "input.json").write_text(json.dumps(payload), encoding="utf-8")
                subprocess.run([sys.executable, "-X", "utf8", "demo_context.py", "--pairs",
                                "input.json", "--output", "."], cwd=path, check=True,
                               stdout=subprocess.PIPE)
                predictions.append((path / "predictions.json").read_bytes())
            self.assertEqual(predictions[0], predictions[1])
            self.assertEqual(len(json.loads(predictions[0])["cases"]), 14)
            self.assertFalse((path / "confirmed.json").exists())
