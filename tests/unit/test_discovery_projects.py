"""Project choice and impact views are local. They never switch an MCP implicitly."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.business import database
from scripts.discovery.catalog import catalog, catalog_text
from scripts.discovery.common import encode
from scripts.discovery.demo import replay, story
from scripts.discovery.domain import Domain
from scripts.discovery.present import changes_text, review_text, show_model
from test_discovery_guardrails import checked, confirmed
from test_discovery_verify import draft


class ProjectViews(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)

    def demo(self, name, topic):
        dm = Domain(database(self.base, name))
        replay(dm, story(topic))
        return dm

    def test_pick_by_purpose_tie_and_no_unrelated_documents_in_catalog(self):
        current = self.demo("工房", "folio")
        self.demo("図書室", "route")
        self.demo("市場", "market")
        current.source("対話", "原文を候補の一覧に出さない", "user")
        before = current.history()["head"]
        found = catalog(self.base, "出席者に配る台紙を追加したい")
        self.assertEqual(found["suggestion"], "工房")
        self.assertEqual(len(found["projects"]), 3)
        self.assertNotIn("原文を候補", encode(found))
        self.assertNotIn("SELECT", catalog_text(found))
        self.assertEqual(catalog(self.base, "貸出の巡回票を確認したい")["suggestion"], "図書室")
        self.assertEqual(catalog(self.base, "空箱の回収券")["suggestion"], "市場")
        self.assertIsNone(catalog(self.base, "関係のない依頼")["suggestion"])
        self.demo("講座", "folio")
        self.assertIsNone(catalog(self.base, "台紙の追加袋数")["suggestion"])
        self.assertEqual(current.history()["head"], before)
        current.withdraw("s1", "合成の撤回")
        self.assertIsNone(catalog(self.base, "工房")["suggestion"])

    def test_limit_is_explicit_and_local_view_identifies_all_keys(self):
        dm = Domain(database(self.base, "試験"))
        dm.source("規定", "得点は本数の2倍")
        dm.propose_model(**draft())
        checked(dm)
        def source(start):
            raw = "案件,本数\n" + "\n".join(f"X{i},7" for i in range(start, start+60))
            return dm.source("表.csv", raw)["id"]
        first = confirmed(dm, dm.run_table(version="p2", key="案件", columns={"n": "本数"}, source=source(0)))
        dm.run_table(version="p2", source=source(60), reuse=first["id"])
        arg = draft()
        arg["model"]["sql"] = "SELECT iif(n=7,90,n*2) AS result,'r' AS basis FROM job"
        arg.update(base="p2", tests=[dict(id=f"new{i}", input={"n": i},
                                           expect=dict(result=i*2, basis="r")) for i in (5, 6)])
        proposal = dm.propose_model(**arg)
        limited = proposal["checks"]["impact"]
        self.assertEqual((limited["checked"], limited["omitted"]), (100, 20))
        self.assertEqual((limited["checked_total"], limited["changes_total"]), (120, 120))
        self.assertIn("全120件再試算", review_text(dm.review(), dm.inspect()))
        self.assertIn("/impact", review_text(dm.review(), dm.inspect()))
        version = proposal["id"]
        head = dm.history()["head"]
        report = dm.changes(version)
        self.assertEqual(report["impact"]["checked"], 120)
        self.assertEqual({c["case_id"] for c in report["impact"]["changes"]},
                         {f"X{i}" for i in range(120)})
        self.assertIn("X119", changes_text(report))
        self.assertIn("計算式", changes_text(report))
        self.assertEqual(dm.history()["head"], head)
        dm.run_case(version="p2", inputs={"n": 7}, case_id="Y")
        self.assertEqual(dm.changes(version), report)
        self.assertEqual(dm.history(first["runs"][0]["id"])["data"]["output"]["result"], 14)

    def test_adopted_model_and_history_are_readable(self):
        dm = self.demo("工房", "folio")
        state = dm.inspect()
        model = show_model(state)
        self.assertIn("20", model)
        self.assertIn("s1", model)
        report = dm.changes("p11")
        self.assertTrue(report["adopted"])
        self.assertEqual(report["versions"], ["p4", "p11"])
        self.assertEqual(report["impact"]["changes"][0]["run"], "u7")
        self.assertIn("u7", changes_text(report))
        self.assertNotIn("impact", dm.changes("p4"))

    def test_scoped_edits_also_protect_decisions_older_than_the_preview(self):
        dm = Domain(database(self.base, "範囲"))
        dm.source("規定", "得点は本数の2倍")
        dm.propose_model(**draft())
        checked(dm)
        oldest = dm.run_case(version="p2", inputs={"n": 51}, case_id="first")
        rows = "番号,本数\n" + "\n".join(f"case{i},8" for i in range(100))
        table = dm.source("試験.csv", rows)
        confirmed(dm, dm.run_table(version="p2", source=table["id"], key="番号", columns={"n": "本数"}))
        quote = "改訂。50本だけは1000点になる。"
        change = dm.source("追加", quote)
        dm.scope_revision(change["id"], "50本に限定", {"match": {"n": 50}})
        arg = draft()
        arg["base"] = "p2"
        arg["model"]["rules"][0]["citations"].append({"source": change["id"], "quote": quote})
        arg["model"]["sql"] = "SELECT iif(n>=50,1000,n*2) AS result, 'r' AS basis FROM job"
        arg["tests"] = [dict(id=f"n{v}", input=dict(n=v), expect=dict(result=r, basis="r"))
                        for v, r in [(49, 98), (50, 1000)]]
        report = dm.propose_model(**arg)["checks"]
        self.assertEqual(report["impact"]["omitted"], 1)
        self.assertFalse(report["impact"]["changes"])
        self.assertEqual(report["outside"], [oldest["id"]])
        self.assertIn("範囲外　first", changes_text(dm.changes()))

    def test_error_outside_preview_blocks_even_without_declared_scope(self):
        dm = Domain(database(self.base, "未指定"))
        dm.source("規定", "得点は本数の2倍")
        dm.propose_model(**draft())
        checked(dm)
        oldest = dm.run_case(version="p2", inputs={"n": 51}, case_id="first")
        rows = "番号,本数\n" + "\n".join(f"case{i},8" for i in range(100))
        table = dm.source("試験.csv", rows)
        confirmed(dm, dm.run_table(version="p2", source=table["id"], key="番号", columns={"n": "本数"}))
        arg = draft()
        arg.update(base="p2", tests=[dict(id=f"new{i}", input={"n": i},
                                          expect=dict(result=i*2, basis="r")) for i in (5, 6)])
        arg["model"]["sql"] = "SELECT iif(n=51, NULL, n*2) AS result, 'r' AS basis FROM job"
        report = dm.propose_model(**arg)["checks"]
        self.assertFalse(report["passed"])
        self.assertEqual(report["error"], "previous_case_error")
        self.assertEqual(report["failed_runs"], [oldest["id"]])
        self.assertIn(oldest["id"], review_text(dm.review(), dm.inspect()))
        self.assertEqual(dm.changes()["impact"]["changes"][0]["kind"], "error")
        self.assertEqual(dm.inspect()["active"]["id"], "p2")
