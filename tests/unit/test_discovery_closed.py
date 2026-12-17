"""Finite businesses can exhaust the supply of new cases across revisions."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.discovery.common import Problem
from scripts.discovery.domain import Domain
from scripts.discovery.mcp import SCHEMAS, invoke
from scripts.discovery.present import review_text
from test_discovery_verify import draft


class Closed(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dm = Domain(Path(tmp.name) / "db")
        self.dm.source("合成", "本数の2倍。対象は1本か2本。")
        self.arg = draft()
        self.arg["model"]["inputs"][0].update(min=1, max=2)

    def check(self, n, expected):
        info = self.dm.review()
        return self.dm.verify_example(info["version"], info["token"], {"n": n}, expected)

    def adopt(self):
        info = self.dm.review()
        return self.dm.adopt(info["version"], info["token"])

    def test_enum_requires_all_local_answers_again_for_each_version(self):
        dm = self.dm
        dm.propose_model(**self.arg)
        check = dm.review()
        self.assertIn("全組合せ", review_text(check, dm.inspect()))
        self.assertEqual(check["independent"]["closed"]["total"], 2)
        self.assertTrue(self.check(1, 2)["matched"])
        with self.assertRaisesRegex(Problem, "full_table_required"):
            self.adopt()
        self.assertTrue(self.check(2, 4)["matched"])
        self.adopt()
        old = dm.run_case(version="p2", inputs={"n": 2})
        # A changed decision needs new evidence for the former test and private answer.
        note = "改訂。2本の場合だけ5点。"
        ref = {"source": dm.source("追補", note)["id"], "quote": note}
        self.arg.update(base="p2", tests=[], changes=[dict(id="t2", expect=dict(result=5, basis="r"),
                                                           why="新配点", **ref)])
        m = self.arg["model"]
        m["rules"][0]["citations"].append(ref)
        m["sql"] = "SELECT iif(n=2,5,n*2) AS result, 'r' AS basis FROM job"
        result = dm.propose_model(**self.arg)
        self.assertTrue(result["checks"]["passed"], result)
        self.assertEqual(result["checks"]["replayed"], 2)
        with self.assertRaisesRegex(Problem, "independent_mismatch"):
            self.adopt()
        with self.assertRaisesRegex(Problem, "already_checked"):
            self.check(2, 5)
        dm.retire_example("v2", "2本だけ追補が発効")
        self.check(2, 5)
        self.assertEqual(dm.review()["independent"]["closed"]["remaining"], [{"n": 1}])
        with self.assertRaisesRegex(Problem, "full_table_required"):
            self.adopt()
        self.check(1, 2)
        self.adopt()
        self.assertEqual(dm.run_case(version=result["id"], inputs={"n": 2})["output"]["result"], 5)
        self.assertEqual(dm.history(old["id"])["data"]["output"]["result"], 4)

    def test_non_exhaustive_cases_and_optional_fields_follow_the_original_rule(self):
        for change in ({"max": 3}, {"optional": True}, {"max": 1000000}):
            arg = draft()
            arg["model"]["inputs"][0].update({"min": 1, "max": 2, **change})
            self.dm.propose_model(**arg)
            self.assertNotIn("closed", self.dm.review()["independent"])
            with self.assertRaisesRegex(Problem, "already_a_test"):
                self.check(2, 4)
            arg["tests"].pop()
            self.assertFalse(self.dm.propose_model(**arg)["checks"]["passed"])

    def test_one_exact_edit_is_expanded_then_subjected_to_all_existing_checks(self):
        dm = self.dm
        dm.propose_model(**self.arg)
        self.check(1, 2)
        self.check(2, 4)
        self.adopt()
        starting = dm.inspect()["active"]
        self.arg.update(base="p2", tests=[])
        def submit(before, after):
            self.arg["model"]["sql"] = dict(before=before, after=after)
            return invoke(dm, "propose_model", self.arg)
        for before, after in (("AS", "as"), ("n*2", "n * 2"), ("job", "job")):
            result = submit(before, after)
            self.assertEqual(result["checks"].get("error"), "ambiguous_sql_edit")
        self.assertEqual(submit("n * 2", "n * 3")["checks"]["failures"][0]["id"], "t1")
        failed = review_text(dm.review(), dm.inspect())
        self.assertIn("n * 2 → n * 3", failed)
        self.assertIn('t1　入力 {"n":1}', failed)
        self.assertIn("本数の2倍", failed)
        self.assertNotIn("/adopt", failed)
        self.assertEqual(submit("job", "job; DELETE FROM job")["status"], "failed")
        self.assertEqual(dm.inspect()["active"], starting)
        success = submit("n * 2", "n + n")
        self.assertTrue(success["checks"]["passed"])
        self.assertEqual(dm.review()["sql_edit"]["before"], "n * 2")
        self.assertIn("n + n", dm.review()["arguments"]["model"]["sql"])
        with self.assertRaisesRegex(Problem, "full_table_required"):
            self.adopt()
        self.check(1, 2)
        self.check(2, 4)
        self.adopt()
        self.assertEqual(dm.inspect()["active"]["id"], success["id"])
        self.assertIn("n * 2", dm.review("p2")["arguments"]["model"]["sql"])
        self.assertEqual(submit("n + n", "n * 2")["checks"]["error"], "stale_base")

    def test_boolean_combinations_and_missing_values(self):
        arg = self.arg
        arg["model"]["inputs"] = [dict(name="n", type="boolean", meaning="旗あり")]
        arg["model"]["sql"] = "SELECT n * 2 AS result, 'r' AS basis FROM job"
        arg["tests"] = [dict(id=f"t{i}", input=dict(n=bool(i)), expect=dict(result=i*2, basis="r"))
                        for i in (0, 1)]
        self.dm.propose_model(**arg)
        self.check(None, None)
        self.check(False, 0)
        self.assertFalse(self.dm.review()["independent"]["ready"])
        self.check(True, 2)
        self.adopt()

    def test_public_correction_is_cited_versioned_and_does_not_count_as_private(self):
        dm = self.dm
        self.arg["tests"][0]["expect"]["result"] = "2"
        bad = dm.propose_model(**self.arg)["id"]
        self.assertNotIn("amend_test", SCHEMAS)
        with self.assertRaisesRegex(Problem, "not_a_failed_test"):
            dm.amend_test(bad, "t2", 7, "s1", "本数の2倍", "変更")
        with self.assertRaisesRegex(Problem, "quote_not_found"):
            dm.amend_test(bad, "t1", 2, "s1", "誤った転記", "変更")
        fix = dm.amend_test(bad, "t1", 2, "s1", "本数の2倍", "本数から数値で算出する")
        self.assertEqual(fix["status"], "candidate")
        self.assertIn("公開試験 t1", review_text(dm.review(), dm.inspect()))
        self.assertEqual(dm.review(bad)["report"]["failures"][0]["expected"]["result"], "2")
        self.assertEqual(dm.review(bad)["arguments"]["model"], dm.review()["arguments"]["model"])
        self.assertFalse(dm.review()["independent"]["ready"])
        with self.assertRaisesRegex(Problem, "stale_candidate"):
            dm.amend_test(bad, "t1", 2, "s1", "本数の2倍", "やり直し")
        self.check(1, 2)
        self.check(2, 4)
        self.adopt()
        self.arg.update(tests=[], base=fix["id"])
        self.arg["model"]["sql"] = dict(before="n * 2", after="n * 3")
        mismatch = dm.propose_model(**self.arg)["id"]
        with self.assertRaisesRegex(Problem, "inherited_test"):
            dm.amend_test(mismatch, "t1", 3, "s1", "本数の2倍", "元の試験を変更")
