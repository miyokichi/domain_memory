"""Exercises of the learner-facing contract independent of any LLM provider."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.discovery.common import Problem, encode
from scripts.discovery.domain import Domain
from scripts.discovery.learner import parse_action
from scripts.discovery.mcp import invoke
from scripts.discovery.present import review_text, summary
from test_discovery_guardrails import checked
from test_discovery_verify import draft


def comparison():
    return {
        "purpose": "得点の計算", "concepts": ["確定本数から配点を計算"],
        "observations": [dict(source="s1", quote="0本は0点")],
        "hypotheses": ["一律2倍", "一律3倍", "4本以上は4倍、ほかは2倍"],
        "probe": {
            "inputs": draft()["model"]["inputs"],
            "sql": [f"SELECT {expr} AS result,'h' AS basis FROM job"
                    for expr in ("n*2", "3*n", "iif(n>=4,4*n,2*n)")],
            "observed": [dict(input={"n": 0}, result=0, source="s1", quote="0本は0点")],
            "cases": [dict(n=n) for n in (0, 1, 4, 7, 4)]},
        "question": "確定本数と配点の関係を確認できますか？"
    }


class Learning(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dm = Domain(Path(tmp.name) / "new.db")
        self.dm.source("配点票", "0本は0点。確定と予約は別の欄。")

    def test_strongest_witness_is_computed_and_tested_after_answer(self):
        arg = comparison()
        self.assertEqual(parse_action(encode(arg))["action"], "ask_user")
        question = invoke(self.dm, "ask_user", arg)
        result = question["comparison"]
        self.assertEqual(result["input"], {"n": 4})
        self.assertEqual(result["outcomes"], [8, 12, 16])
        self.assertEqual(result["different_pairs"], 3)
        self.assertIn("仮説2なら 12", summary("ask_user", question))
        self.assertIsNone(self.dm.inspect()["active"])
        arg["question"] = "どれでしょうか"
        with self.assertRaisesRegex(Problem, "already_asked"):
            self.dm.ask_user(**arg)
        self.dm.source("回答", "配点は常に確定本数の2倍です", "user")
        arg = draft()
        ref = {"source": "s3", "quote": "確定本数の2倍"}
        arg["answers"] = [dict(question=question["id"], **ref)]
        arg["model"]["rules"][0]["citations"] = [ref]
        self.assertEqual(self.dm.propose_model(**arg)["checks"]["error"], "witness_test_required")
        arg["tests"].append({"id": "witness", "input": result["input"], "expect": dict(result=8, basis="r")})
        self.assertTrue(self.dm.propose_model(**arg)["checks"]["passed"])
        checked(self.dm, {"n": 8}, 16)
        self.assertFalse(self.dm.inspect()["questions"])

    def test_irrelevant_redundant_or_impossible_questions_never_open(self):
        probe = comparison()
        probe["probe"]["sql"].pop()
        probe["hypotheses"].pop()
        probe["probe"]["cases"] = [{"n": 0}]
        with self.assertRaisesRegex(Problem, "indistinguishable_hypotheses"):
            self.dm.ask_user(**probe)
        probe["probe"]["cases"] = [{"n": 3}]
        probe["probe"]["sql"][1] = "SELECT n+n AS result, 'h' AS basis FROM job"
        with self.assertRaisesRegex(Problem, "indistinguishable_hypotheses"):
            self.dm.ask_user(**probe)
        probe["probe"]["sql"][1] = "SELECT n+1 AS result, 'h' AS basis FROM job"
        with self.assertRaisesRegex(Problem, "contradicts_observation"):
            self.dm.ask_user(**probe)
        probe["probe"]["sql"][1] = "DROP TABLE job"
        with self.assertRaisesRegex(Problem, "select_required"):
            self.dm.ask_user(**probe)
        self.assertFalse(self.dm.inspect()["questions"])

    def test_same_answers_with_different_reason_are_not_witnesses(self):
        arg = comparison()
        arg["probe"]["observed"] = []
        arg["probe"]["sql"] = [f"SELECT NULL AS result, 'h' AS basis, '{s}'||n AS reason FROM job"
                               for s in "abc"]
        with self.assertRaisesRegex(Problem, "indistinguishable_hypotheses"):
            self.dm.ask_user(**arg)

    def concept(self):
        self.dm.source("定義", "得点は本数の2倍。確定本数は実績欄。予約分は含めない。")
        arg = draft()
        model = arg["model"]
        model["inputs"][0]["unit"] = "本"
        model["rules"][0]["citations"][0]["source"] = "s2"
        model["concepts"] = [dict(field="n", relation="確定した本数を使い、予約分は含めない",
                                 aliases=["実績欄"], distinct=["予約分"],
                                 citations=[dict(source="s2", quote="確定本数は実績欄。予約分は含めない。")])]
        return arg

    def test_distinctions_block_wrong_columns_and_persist(self):
        arg = self.concept()
        version = self.dm.propose_model(**arg)["id"]
        self.assertIn("区別する項目　予約分", review_text(self.dm.review(), self.dm.inspect()))
        checked(self.dm)
        dm = Domain(self.dm.journal.path)
        sheet = dm.source("追加.csv", "実績欄,予約分（本）\n4,12")
        with self.assertRaisesRegex(Problem, "excluded_concept"):
            dm.run_table(version=version, source=sheet["id"], columns=dict(n="予約分（本）"))
        mapping = dm.run_table(version=version, source=sheet["id"], columns=dict(n="実績欄"))
        self.assertIn("予約分は含めない", summary("run_table", mapping))
        arg.update(base=version)
        del arg["model"]["concepts"]
        self.assertEqual(dm.propose_model(**arg)["checks"]["error"], "concept_change_requires_evidence")

    def test_concept_alias_must_have_evidence_and_consistent_meaning(self):
        arg = self.concept()
        definition = arg["model"]["concepts"][0]
        definition["citations"][0]["quote"] = "引用の捏造"
        self.assertEqual(self.dm.propose_model(**arg)["checks"]["error"], "quote_not_found")
        definition["aliases"].append(" 予約 分")
        self.assertEqual(self.dm.propose_model(**arg)["checks"]["error"], "conflicting_concept")
