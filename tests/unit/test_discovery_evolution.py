"""Developer-authored synthetic schema migrations. Not part of provider accuracy."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.discovery.domain import Domain
from scripts.discovery.mcp import invoke
from test_discovery_verify import draft


class Evolution(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "study.db"
        self.dm = Domain(self.path)
        self.dm.source("配点表", "得点は本数の2倍")
        self.dm.propose_model(**draft())
        self.dm.verify_example("p2", self.dm.review()["token"], {"n": 8}, 16)
        self.dm.adopt("p2", self.dm.review()["token"])

    def test_new_attribute_fixes_original_but_cannot_swap_case(self):
        run = self.dm.run_case(version="p2", inputs={"n": 3})
        self.assertEqual(run["output"]["result"], 6)
        complaint = "この3本は9点です。"
        source = self.dm.source("指摘", complaint, "user")
        issue = self.dm.report_error(run=run["id"], source=source["id"], quote=complaint, question="対象者の違い？")
        policy = "訂正。会員は3倍、一般は2倍。先の3本は会員。例の1本と2本は一般。"
        evidence = {"source": self.dm.source("確認", policy, "user")["id"], "quote": policy}
        arg = draft()
        arg.update(base="p2", reason="対象者の区分を追加")
        arg["model"]["inputs"].append(dict(name="kind", type="text", choices=["一般", "会員"], meaning="対象者"))
        arg["model"]["rules"] = [dict(id="r", citations=[evidence], claim="一般2倍"),
                                 dict(id="member", citations=[evidence], claim="会員3倍")]
        arg["model"]["sql"] = ("SELECT n*CASE kind WHEN '会員' THEN 3 ELSE 2 END AS result, "
                               "CASE kind WHEN '会員' THEN 'member' ELSE 'r' END AS basis FROM job")
        arg["changes"] = [dict(id=t["id"], input=dict(**t["input"], kind="一般"), expect=t["expect"],
                               why="旧例の対象者を確認", **evidence) for t in arg["tests"]]
        arg["tests"] = [{"id": "correct", "input": {"n": 3, "kind": "会員"},
                         "expect": {"result": 9, "basis": "member"}},
                        {"id": "other", "input": {"n": 4, "kind": "会員"},
                         "expect": {"result": 12, "basis": "member"}}]
        arg["resolutions"] = [{"issue": issue["id"], **evidence, "test": "other"}]
        result = invoke(self.dm, "propose_model", arg)
        self.assertEqual(result["checks"]["error"], "counterexample_input_changed")
        self.assertEqual(self.dm.inspect()["active"]["id"], "p2")
        arg["resolutions"][0]["test"] = "correct"
        result = invoke(self.dm, "propose_model", arg)
        self.assertTrue(result["checks"]["passed"])
        self.assertEqual(result["checks"]["impact"]["changes"][0]["kind"], "now_held")
        self.assertEqual(self.dm.review()["independent"]["failed"], ["v1"])
        self.dm.retire_example("v1", "会員区分を含まない旧例。確認した一般の例へ移行")
        self.dm.verify_example(result["id"], self.dm.review()["token"], {"n": 8, "kind": "一般"}, 16)
        self.dm.adopt(result["id"], self.dm.review()["token"])
        dm = Domain(self.path)
        self.assertEqual(dm.history(run["id"])["data"]["output"]["result"], 6)
        self.assertFalse(dm.inspect()["issues"])
        for case, expected in (({"n": 3}, None), ({"n": 3, "kind": "会員"}, 9), ({"n": 3, "kind": "一般"}, 6)):
            self.assertEqual(dm.run_case(version=result["id"], inputs=case)["output"]["result"], expected)

    def test_report_model_gap_on_a_held_input(self):
        run = self.dm.run_case(version="p2", inputs={"n": 1, "label": "A"})
        self.assertEqual(run["status"], "held")
        src = self.dm.source("利用者", "ラベルAを扱えますか", "user")["id"]
        result = self.dm.report_error(run=run["id"], source=src, quote="ラベルA", question="ラベルの扱いは？")
        self.assertEqual(result["previous"]["reason"], "unknown_input")
