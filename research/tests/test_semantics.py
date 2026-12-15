"""B3 contract tests. These fixtures are independent of the offline scorer."""
from copy import deepcopy
import json
from pathlib import Path
import unittest
from unittest.mock import Mock

from semantic_proposal import inspect_context, mask_pair, propose, validate_proposal
from semantic_transfer import extract, freeze, run_transfer

ROOT = Path(__file__).resolve().parents[1]
LAB = ROOT / "v03b_b3"
B2 = ROOT / "results/v03b"


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def case(key):
    return next(row for row in read(B2 / "predictions.json")["cases"] if row["case_id"] == key)


class ProposalTests(unittest.TestCase):
    def setUp(self):
        self.pair = case("K05")
        self.masked, self.sources = mask_pair(self.pair, "lab-D")
        self.response = read(LAB / "fixtures/proposal_response.json")

    def test_m01_confirmed_cases_have_no_semantic_evidence(self):
        rows = [inspect_context(c) for c in read(B2 / "confirmed.json")["cases"]]
        self.assertEqual([r["case_id"] for r in rows], ["S01", "S04", "S09", "S10"])
        self.assertTrue(all(r["status"] == "insufficient_context" for r in rows))
        self.assertEqual(rows[0]["missing"], ["source_cell", "legend"])
        self.assertIsNone(rows[0]["sources"][0]["source_cell"])
        self.assertNotIn("S10-1", json.dumps(rows))
        self.assertEqual([r["missing"] for r in rows[1:]], [["missing_context"]] * 3)
        for c in read(ROOT / "results/v03a/conflicts.json")["known_regressions"]["cases"]:
            self.assertTrue(all(o["result"] == "UNKNOWN" for o in c["observations"]))

    def test_m02_derived_legend_scoped_by_target_and_version(self):
        row = read(B2 / "confirmed.json")["cases"][0]
        legends = []
        for i, s in enumerate(row["sources"]):
            s["source_cell"] = f"Z{i+1}"
            legends.append(dict(document_id=s["document_id"], revision=s["revision"], sheet=s["sheet"],
                                cell=s["cell"], observation_id=s["observation_id"], note=s["source_cell"],
                                source_cell="B4", link="explicit_legend", link_evidence="注記参照欄",
                                symbol=s["quote"][-1], meaning=["試料群甲", "試料群乙"][i],
                                quote="αは試料群甲、βは試料群乙"))
        self.assertEqual(inspect_context(row)["missing"], ["legend"])
        with self.assertRaises(ValueError):
            mask_pair(row, "new")
        for field in ("revision", "document_id", "cell", "sheet", "note", "symbol", "link_evidence"):
            bad = deepcopy(legends)
            bad[0][field] = "" if field == "link_evidence" else "other"
            self.assertEqual(inspect_context(row, bad)["status"], "insufficient_context")
        bad = deepcopy(legends)
        bad[0].update(quote="αは採用", meaning="採用")
        self.assertEqual(inspect_context(row, bad)["missing"], ["legend"])
        self.assertEqual(inspect_context(row, legends)["status"], "scoped_candidate")
        self.assertEqual(inspect_context(row, legends + legends)["status"], "insufficient_context")
        row["references"][0]["revision"] = "different"
        self.assertEqual(inspect_context(row, legends)["status"], "insufficient_context")

    def test_m11_duplicate_proposal_and_missing_evidence_response(self):
        self.response["proposals"].append(deepcopy(self.response["proposals"][0]))
        with self.assertRaises(ValueError):
            validate_proposal(self.masked, self.response)
        empty = dict(batch="lab-D", proposals=[], reason="根拠不足")
        self.assertEqual(validate_proposal(self.masked, empty), [])
        del empty["reason"]
        with self.assertRaises(ValueError):
            validate_proposal(self.masked, empty)

    def test_m03_m06_mask_from_b2_exact_and_reversible(self):
        self.assertEqual(self.masked, read(LAB / "inputs/discovery.json"))
        provider = Mock(return_value=self.response)
        result = propose(self.masked, provider)
        provider.assert_called_once_with(self.masked)
        self.assertEqual(self.sources["f"]["source_cell"], "F8")
        self.assertEqual(result[0]["values"][0]["difference"], [3, 4, "底"])
        self.assertEqual(result[0]["values"][0]["span"], [3, 5, "底部"])
        self.assertEqual(result[1]["kind"], "aggregation_method")
        self.assertEqual(result[1]["unverified"], ["population", "aggregation_scope"])
        self.assertNotIn("difference", self.response["proposals"][0]["values"][0])
        self.pair["sources"].reverse()
        for source in self.pair["sources"]:
            source.update(selected=True, usage="allowed", score="fake", expected="leak")
            old = source["observation_id"]
            source["observation_id"] = "changed-" + old
            for d in self.pair["differences"]:
                d["spans"]["changed-" + old] = d["spans"].pop(old)
        self.assertEqual(mask_pair(self.pair, "lab-D")[0], self.masked)

    def test_m04_local_ids_and_alternative_candidates(self):
        other, _ = mask_pair(case("K06"), "other")
        with self.assertRaises(ValueError):
            validate_proposal(other, self.response)
        extra = deepcopy(self.response["proposals"][0])
        extra["definition"] = "別解釈"
        self.response["proposals"].append(extra)
        result = validate_proposal(self.masked, self.response)
        self.assertEqual(len({p["candidate_id"] for p in result}), 3)
        self.assertTrue(all(p["status"] == "proposed" for p in result))

    def test_m05_span_bounds_inclusion_alignment_and_other_difference(self):
        text = self.masked["items"][0]["text"]
        for span in ([-1, 5, "底部"], [3, 50, text[3:]], [True, 5, text[1:5]],
                     [4, 5, "部"], [3, 5, "上部"], [3, 11, text[3:11]]):
            bad = deepcopy(self.response)
            bad["proposals"][0]["values"][0].update(span=span, value=span[2])
            with self.assertRaises(ValueError):
                validate_proposal(self.masked, bad)
        self.response["proposals"][0]["values"][0]["ref"] = "g"
        with self.assertRaises(ValueError):
            validate_proposal(self.masked, self.response)

    def test_m05_no_guess_on_missing_or_contaminated_evidence(self):
        for key in ("subject", "definition", "exclude", "extract_when", "values"):
            bad = deepcopy(self.response)
            del bad["proposals"][0][key]
            with self.assertRaises(ValueError):
                validate_proposal(self.masked, bad)
        self.response["proposals"][0]["values"].pop()
        with self.assertRaises(ValueError):
            validate_proposal(self.masked, self.response)
        self.pair["sources"][0]["quote"] += " 使用禁止"
        with self.assertRaises(ValueError):
            mask_pair(self.pair, "unsafe")


class TransferTests(unittest.TestCase):
    def setUp(self):
        self.defs = read(LAB / "fixtures/frozen_definitions.json")
        self.frozen = freeze(self.defs)
        self.items = {x["obs"]: x for x in read(LAB / "inputs/transfer.json")["items"]}
        self.links = read(LAB / "inputs/references.json")["links"]
        self.fixed = read(ROOT / "examples/v03b/b3/fixed_transfer.json")

    def run_one(self, name):
        return extract(self.frozen, self.items[name], self.links, Mock(return_value=self.fixed[name]))

    def test_m06_one_masked_observation_and_frozen_definition_only(self):
        item = dict(self.items["u01"], selected=True, usage="fake", candidate_context="leak")
        provider = Mock(return_value=self.fixed["u01"])
        first = extract(self.frozen, item, self.links, provider)
        self.assertEqual(provider.call_args.args[0], dict(self.defs, item=dict(
            obs="p", ref="f", text=item["text"])))
        self.assertEqual(first[0]["ref"], "r07")
        self.assertEqual(first[0]["source"]["source_cell"], "A7")
        item.update(obs="new", ref="alias")
        second = extract(self.frozen, item, [dict(self.links[0], obs="new", ref="alias")], provider)
        self.assertEqual(provider.call_args_list[0], provider.call_args_list[1])
        self.assertEqual(second[0]["ref"], "alias")

    def test_m07_m08_partial_and_new_words_do_not_mutate_vocabulary(self):
        a, b = self.run_one("u17")
        self.assertEqual([a["status"], b["status"]], ["known", "unknown"])
        self.assertIsNone(b["value"])
        self.assertTrue(b["reason"])
        novel = self.run_one("u08")
        self.assertEqual([r["status"] for r in novel], ["novel", "novel"])
        self.assertEqual([r["value"] for r in novel], ["中央部", "中央値"])
        self.assertEqual(self.frozen.payload(), self.defs)
        self.fixed["u08"]["rows"][0]["status"] = "known"
        with self.assertRaises(ValueError):
            self.run_one("u08")

    def test_m09_m10_subject_negation_and_competing_readings(self):
        for name, expected in [("u05", [None, "平均値"]), ("u13", [None, None]),
                               ("u15", ["上部", None]), ("u11", [None, None]),
                               ("u16", ["上部", "最小値"])]:
            self.assertEqual([r["value"] for r in self.run_one(name)], expected)

    def test_m05_reject_wrong_document_version_ref_or_false_citation(self):
        self.items["u01"]["revision"] = "2"
        with self.assertRaises(ValueError):
            self.run_one("u01")
        self.items["u01"]["revision"] = "1"
        for bad in (dict(ref="other"), dict(obs="other"), dict(span=[-1, 2, "底部"]),
                    dict(value="上部"), dict(span=[3, 5, "上部"]), dict(usage="allowed")):
            original = deepcopy(self.fixed["u01"])
            self.fixed["u01"]["rows"][0].update(bad)
            with self.assertRaises(ValueError):
                self.run_one("u01")
            self.fixed["u01"] = original
        self.links.append(self.links[0])
        with self.assertRaises(ValueError):
            self.run_one("u01")

    def test_m11_freeze_hash_version_and_provider_mutation(self):
        self.assertEqual(self.frozen, freeze(dict(reversed(list(self.defs.items())))))
        self.defs["definitions"][0]["vocabulary"].append("extra")
        self.assertNotEqual(self.frozen.sha256, freeze(self.defs).sha256)
        self.assertNotIn("extra", self.frozen.payload()["definitions"][0]["vocabulary"])
        original = self.frozen.payload()
        def mutate(prompt):
            prompt["definitions"][0]["vocabulary"].clear()
            return self.fixed["u01"]
        extract(self.frozen, self.items["u01"], self.links, mutate)
        self.assertEqual(original, self.frozen.payload())
        self.defs["definitions"].append(self.defs["definitions"][0])
        with self.assertRaises(ValueError):
            freeze(self.defs)

    def test_m11_errors_never_count_as_unknown_or_skip_next_item(self):
        valid = self.fixed["u01"]
        a, b = valid["rows"]
        errors = ["{", '{"version":"1","version":"1"}', dict(valid, version="new"),
                  dict(valid, rows=[a, a]), dict(valid, rows=[b]), TimeoutError(), OSError()]
        for invalid in errors:
            provider = Mock(side_effect=[invalid, self.fixed["u08"]])
            result = run_transfer(self.frozen, [self.items["u01"], self.items["u08"]], self.links,
                                  lambda _: provider)
            self.assertEqual([r["obs"] for r in result["errors"]], ["u01"])
            self.assertEqual([r["status"] for r in result["rows"]], ["novel", "novel"])
            self.assertEqual(provider.call_count, 2)


class ExperimentTests(unittest.TestCase):
    def test_local_transport_uses_only_loopback_and_no_tools(self):
        from unittest.mock import patch
        import demo_semantics as demo
        with patch("demo_semantics.http.client.HTTPConnection") as connection:
            reply = connection.return_value.getresponse.return_value
            reply.status = 200
            reply.read.return_value = b'{"choices":[{"message":{"content":"{}"}}]}'
            self.assertEqual(demo.local_chat("local", 1234, "instruction", {"item": "text"}), "{}")
            self.assertEqual(connection.call_args.args, ("127.0.0.1", 1234))
            method, path, body, headers = connection.return_value.request.call_args.args
            self.assertEqual((method, path), ("POST", "/v1/chat/completions"))
            self.assertNotIn("tools", json.loads(body))
            self.assertNotIn("Authorization", headers)

    def test_m06_m12_replay_no_gold_and_no_second_freeze_for_same_version(self):
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        import demo_semantics as demo
        paths = []
        def audit(path):
            paths.append(path)
            self.assertNotIn("scoring", path.parts)
            return read(path)
        with TemporaryDirectory() as directory, patch.object(demo, "read", audit):
            out = Path(directory)
            demo.experiment(out)
            first = read(out / "fixed/predictions.json")
            self.assertEqual((len(first["rows"]), first["errors"]), (16, []))
            self.assertEqual(len(read(out / "confirmed.json")), 4)
            self.assertEqual(len(read(out / "fixed/discovery.json")["proposals"]), 2)
            self.assertLess(paths.index(LAB / "fixtures/frozen_definitions.json"),
                            paths.index(LAB / "inputs/transfer.json"))
            demo.experiment(out, replay=out / "fixed/responses.json")
            self.assertEqual(first, read(out / "replay/predictions.json"))
            changed = read(LAB / "fixtures/frozen_definitions.json")
            changed["definitions"][0]["definition"] = "差替え"
            with self.assertRaises(ValueError):
                demo.save_snapshot(out, freeze(changed))

    def test_m11_record_local_failures_without_fallback_or_gold(self):
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        import demo_semantics as demo
        with TemporaryDirectory() as directory, patch.object(demo, "local_chat", side_effect=TimeoutError) as chat:
            out = Path(directory)
            demo.experiment(out, model="offline-test")
            self.assertEqual(chat.call_count, 19)
            self.assertNotIn("definitions", chat.call_args_list[0].args[-1])
            report = read(out / "local/predictions.json")
            self.assertEqual(report["rows"], [])
            self.assertEqual(len(report["errors"]), 18)
            self.assertTrue(read(out / "local/discovery.json")["error"])

    def test_m09_independent_scoring_detects_wrong_referent_and_failed_calls(self):
        from report_semantics import measure
        defs = freeze(read(LAB / "fixtures/frozen_definitions.json"))
        items = read(LAB / "inputs/transfer.json")["items"]
        links = read(LAB / "inputs/references.json")["links"]
        response = read(ROOT / "examples/v03b/b3/fixed_transfer.json")["u05"]
        response["rows"][0] = dict(obs="p", attribute="X1", status="known",
                                   value="上部", ref="f", span=[2, 4, "上部"])
        sample = [items[4], items[12]]
        provider = Mock(side_effect=[response, TimeoutError()])
        result = run_transfer(defs, sample, links, lambda _: provider)
        score = measure(result, ["u05", "u13"])
        self.assertEqual(score["assertions_on_unknown"], 1)
        self.assertEqual(score["failed_calls"], 1)
        self.assertEqual(score["fully_correct_attributes"], [1, 4])
        self.assertEqual(score["by_expected_state"]["unknown"], [0, 3])
