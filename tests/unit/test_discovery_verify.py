from copy import deepcopy
import unittest

from scripts.discovery.common import Problem
from scripts.discovery.verify import bind_detail_rows, cite, question, validate


def doc(key, body="合成：得点は本数の2倍"):
    return dict(id=key, text=body, title="資料", kind="document")


def draft():
    return {
        "base": "new", "reason": "資料による", "answers": [],
        "model": {"purpose": "得点", "scope": "合成", "inputs": [
            dict(name="n", type="integer", meaning="本数", min=0)],
            "rules": [dict(id="r", claim="2倍", citations=[dict(source="s1", quote="本数の2倍")])],
            "sql": "SELECT n * 2 AS result, 'r' AS basis FROM job"},
        "tests": [dict(id=f"t{i}", input={"n": i}, expect=dict(result=i*2, basis="r")) for i in (1, 2)]}


def ask():
    return dict(purpose="得点", concepts=["本数と得点"], observations=[dict(source="s1", quote="本数")],
                hypotheses=["全員", "一部のみ"], witness="1本でも2点か対象外か", question="例外はありますか")


class ValidationTests(unittest.TestCase):
    def setUp(self):
        self.state = dict(sources=[doc("s1")], questions=[], issues=[], active=None)
        self.arg = draft()

    def test_named_categories_must_come_from_cited_documents(self):
        self.state["sources"][0]["text"] = "本数の2倍。非公開と番号AB。"
        self.state["sources"].append(doc("s2", "掲載　公開。番号A。"))
        field = {"name": "label", "meaning": "種別", "type": "text", "choices": ["公開", "非公開"]}
        self.arg["model"]["inputs"].append(field)
        for test in self.arg["tests"]:
            test["input"]["label"] = "公開"
        with self.assertRaisesRegex(Problem, "ungrounded_choice.*公開"):
            validate(self.state, self.arg)
        field["choices"] = ["A", "AB"]
        with self.assertRaisesRegex(Problem, "ungrounded_choice.*A"):
            validate(self.state, self.arg)
        self.arg["model"]["rules"][0]["citations"].append({"source": "s2", "quote": "番号A"})
        for test in self.arg["tests"]:
            test["input"]["label"] = "AB"
        self.assertTrue(validate(self.state, self.arg)["passed"])
        field["choices"].append("X")
        with self.assertRaisesRegex(Problem, "ungrounded_choice.*X"):
            validate(self.state, self.arg)

    def test_evidence_and_test_coverage(self):
        validated = validate(self.state, self.arg)
        self.assertEqual(validated["missing_checked"], ["n"])
        self.assertTrue(validated["passed"])
        rule = self.arg["model"]["rules"][0]
        rule["citations"][0]["quote"] = "仮説"
        with self.assertRaisesRegex(Problem, "quote_not_found"):
            validate(self.state, self.arg)
        rule["citations"][0]["quote"] = "本数"
        self.arg["model"]["rules"].append(dict(rule, id="r2"))
        with self.assertRaisesRegex(Problem, "unexercised_rules"):
            validate(self.state, self.arg)

    def test_linking_answers_to_evidence(self):
        self.state["questions"] = [dict(id="q2", **question(self.state, ask()))]
        with self.assertRaisesRegex(Problem, "unresolved_questions"):
            validate(self.state, self.arg)
        self.arg["answers"] = [dict(question="q2", source="s1", quote="本数")]
        with self.assertRaisesRegex(Problem, "new_evidence_required"):
            validate(self.state, self.arg)
        ref = {"source": "s3", "quote": "例外なし"}
        self.state["sources"].append(doc("s3", "回答\n例外なし"))
        self.arg["answers"] = [dict(ref, question="q2")]
        self.assertEqual(cite(self.state, ref)["line"], 2)
        with self.assertRaisesRegex(Problem, "missing_rule_evidence"):
            validate(self.state, self.arg)
        self.arg["model"]["rules"][0]["citations"].append(ref)
        self.assertTrue(validate(self.state, self.arg)["passed"])

    def test_change_requires_new_evidence_and_explicit_regression_migration(self):
        self.state["active"] = dict(id="p2", **deepcopy(self.arg))
        self.arg["base"] = "p2"
        self.arg["model"]["sql"] = "SELECT CASE n WHEN 1 THEN 0 ELSE n*2 END AS result, 'r' AS basis FROM job"
        self.arg["tests"] = [dict(id=f"t{i}", input={"n": i}, expect=dict(result=i*2, basis="r"))
                             for i in (0, 3)]
        report = validate(self.state, self.arg)
        self.assertFalse(report["passed"])
        self.assertEqual(report["failures"][0]["id"], "t1")
        self.arg["changes"] = [dict(id="t1", why="例外", expect=dict(result=0, basis="r"),
                                    source="s1", quote="本数")]
        with self.assertRaisesRegex(Problem, "new_evidence_required"):
            validate(self.state, self.arg)
        self.state["sources"].append(doc("s4", "1本なら0点"))
        ref = {"source": "s4", "quote": "1本なら0点"}
        self.arg["changes"][0].update(ref)
        self.arg["model"]["rules"][0]["citations"].append(ref)
        report = validate(self.state, self.arg)
        self.assertTrue(report["passed"])
        self.assertEqual(report["replayed"], 2)
        self.assertEqual(report["replaced"]["t1"]["expect"]["result"], 2)
        self.assertEqual(self.state["active"]["tests"][0]["expect"]["result"], 2)

    def test_collection_binding_changes_no_expected_values_and_rejects_mixed_shapes(self):
        self.arg["model"]["sql"] = "SELECT sum(n)*2 AS result, 'r' AS basis FROM job"
        tests = self.arg["tests"]
        tests[0]["input"] = {"items": [{"n": 1}]}
        report = validate(self.state, self.arg)
        self.assertIsNone(bind_detail_rows(self.arg, report))
        tests[1]["input"] = {"items": [{"n": 1}, {"n": 1}]}
        report = validate(self.state, self.arg)
        fixed = bind_detail_rows(self.arg, report)
        self.assertTrue(validate(self.state, fixed)["passed"])
        self.assertEqual(fixed["tests"], self.arg["tests"])
        self.assertNotIn("items", self.arg["model"])
        tests[1]["input"]["items"][1]["unrecognised"] = 3
        self.assertIsNone(bind_detail_rows(self.arg, report))

    def test_discrepancy_is_not_its_own_confirmation(self):
        evidence = dict(source="s3", quote="2倍")
        self.state["sources"].append(doc("s3"))
        self.state["issues"] = [dict(id="i4", run="u2", input={"n": 1})]
        self.arg["resolutions"] = [dict(issue="i4", **evidence)]
        self.arg["model"]["rules"][0]["citations"].append(evidence)
        with self.assertRaisesRegex(Problem, "new_evidence_required"):
            validate(self.state, self.arg)
