"""Reproductions of the four observed failure modes, using synthetic data only."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.discovery.common import Problem, encode
from scripts.discovery.demo import replay, story
from scripts.discovery.domain import Domain
from scripts.discovery.mcp import call
from scripts.discovery.present import review_text
from test_discovery_verify import draft


def checked(dm, inputs=None, expected=8):
    info = dm.review()
    dm.verify_example(info["version"], info["token"], inputs or {"n": 4}, expected)
    info = dm.review()
    return dm.adopt(info["version"], info["token"])


def confirmed(dm, preview):
    info = dm.review_mapping(preview["id"])
    return dm.confirm_mapping(info["id"], info["token"])


class Guardrails(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "test.db"
        self.dm = Domain(self.path)

    def prepare(self):
        self.dm.source("規定 第1版", "得点は本数の2倍")
        self.dm.propose_model(**draft())
        checked(self.dm)

    def test_unmentioned_bounds_and_missed_questions_are_visible_to_operator(self):
        dm = self.dm
        dm.source("配点", "本数の2倍。積載可能な本数は責任者に確認してください。")
        arg = draft()
        arg["model"]["inputs"][0]["max"] = 9999999999
        dm.propose_model(**arg)
        review = review_text(dm.review(), dm.inspect())
        self.assertIn("入力の上限　本数　9999999999", review)
        self.assertIn("資料に確認の指示", review)
        self.assertIn("積載可能な本数は責任者", review)

    def test_self_consistent_but_wrong_cannot_be_adopted(self):
        dm = self.dm
        dm.source("規定", "得点は本数の2倍")
        bad = draft()
        bad["model"]["sql"] = bad["model"]["sql"].replace("* 2", "* 3")
        for t in bad["tests"]:
            t["expect"]["result"] = t["input"]["n"] * 3
        result = dm.propose_model(**bad)
        self.assertTrue(result["checks"]["passed"])  # Only the author's own cases agree.
        token = dm.review()["token"]
        instructions = review_text(dm.review(), dm.inspect())
        self.assertIn("計算式の数値　3", instructions)
        self.assertIn(f"--verify p2 {token} -", instructions)
        self.assertNotIn("/adopt", instructions)
        with self.assertRaisesRegex(Problem, "independent_example_required"):
            dm.adopt("p2", token)
        with self.assertRaisesRegex(Problem, "already_a_test"):
            dm.verify_example("p2", token, {"n": 1}, 3)
        outcome = dm.verify_example("p2", token, {"n": 12789}, 25578)
        self.assertFalse(outcome["matched"])
        self.assertNotIn(token, review_text(dm.review(), dm.inspect()))
        self.assertEqual(outcome["actual"]["result"], 38367)
        dm = Domain(self.path)
        with self.assertRaisesRegex(Problem, "independent_mismatch"):
            checked(dm, {"n": 0}, 0)
        self.assertIsNone(dm.inspect()["active"])
        for name, args in [("inspect_domain", {}), ("domain_history", {"event": "p2"}),
                           ("domain_history", {})]:
            self.assertNotIn("12789", encode(call(dm, name, args)))
        dm.propose_model(**bad)
        with self.assertRaisesRegex(Problem, "independent_mismatch"):
            dm.adopt(dm.review()["version"], dm.review()["token"])
        dm.propose_model(**draft())
        checked(dm)
        self.assertEqual(dm.run_case(version=dm.inspect()["active"]["id"], inputs={"n": 5})["output"]["result"], 10)

    def test_mapping_requires_local_review_and_cannot_be_reused_beforehand(self):
        dm = self.dm
        replay(dm, story("folio"))
        body = "ID,仮申込（人）,当日の来場実人数,棚,札\nF07,25,,0,0"
        src = dm.source("来場票.csv", body)["id"]
        args = dict(version="p11", source=src, key="ID",
                    columns={"attendance": "仮申込（人）", "tags": "札", "shelf": "棚"})
        review = dm.run_table(**args)
        self.assertEqual(review["status"], "awaiting_mapping")
        self.assertIn("当日の来場実人数", encode(review))
        self.assertNotIn("runs", review)
        self.assertNotIn("token", review)
        with self.assertRaises(Problem):
            dm.run_table(version="p11", source=src, reuse=review["id"])
        with self.assertRaisesRegex(Problem, "review_token_mismatch"):
            dm.confirm_mapping(review["id"], "wrong")
        args["columns"]["attendance"] = "当日の来場実人数"
        preview = dm.run_table(**args)
        batch = confirmed(dm, preview)
        self.assertEqual(batch["runs"][0]["output"]["reason"], "missing_input")
        src2 = dm.source("別日.csv", body.replace("25,,", "25,2,"))["id"]
        head = dm.history()["head"]
        options = dm.table_options(src2)
        self.assertEqual(options["binding"]["columns"]["attendance"], "当日の来場実人数")
        self.assertEqual(options["reuse"], batch["id"])
        self.assertEqual(options["sample"][0]["当日の来場実人数"], "2")
        self.assertEqual(dm.history()["head"], head)
        other = dm.source("さらに別日.csv", body.replace("当日の来場実人数", "来場実人数"))["id"]
        self.assertNotIn("reuse", dm.table_options(other))
        repeat = dm.run_table(version="p11", source=src2, reuse=batch["id"])
        self.assertEqual(repeat["runs"][0]["output"]["result"], 1)
        self.assertEqual(dm.history(repeat["runs"][0]["id"])["data"]["case_id"], "F07")

    def test_local_feedback_is_atomic_and_only_pauses_the_selected_case(self):
        self.prepare()
        dm = self.dm
        def run(key, n):
            return dm.run_case(version="p2", inputs={"n": n}, case_id=key)
        a = run("A", 5)
        b = run("B", 5)
        before = dm.history()["head"]
        self.assertEqual([row["case_id"] for row in dm.recent_runs()], ["B", "A"])
        self.assertEqual(dm.history()["head"], before)
        self.assertTrue(call(dm, "flag", {})["isError"])
        for key, category in (("u999", "unknown"), ("s1", "input"), (a["id"], "wrong")):
            with self.assertRaises(Problem):
                dm.flag(key, category, "無効な指摘")
            self.assertEqual(dm.history()["head"], before)
        entry = dm.flag(a["id"], "exception", "特例に該当するか要確認")
        self.assertEqual(dm.history(entry["source"])["data"]["kind"], "user")
        self.assertEqual([row["id"] for row in dm.recent_runs()], [b["id"]])
        again = dm.history()["head"]
        with self.assertRaisesRegex(Problem, "already_reported"):
            dm.flag(a["id"], "interpretation", "同じ試算")
        self.assertEqual(dm.history()["head"], again)
        self.assertEqual(run("A", 6)["output"]["reason"], "disputed_case")
        self.assertEqual(run("B", 5)["output"]["result"], 10)
        self.assertEqual(dm.history(a["id"])["data"]["output"]["result"], 10)
        self.assertEqual(dm.inspect()["active"]["id"], "p2")

    def test_only_the_right_case_can_resolve_a_dispute(self):
        self.prepare()
        dm = self.dm
        def table(rows):
            s = dm.source("票.csv", "案件,本数\n" + rows)["id"]
            if not hasattr(self, "binding"):
                self.binding = confirmed(dm, dm.run_table(version="p2", source=s, key="案件",
                                                          columns={"n": "本数"}))
                return self.binding["runs"]
            return dm.run_table(version="p2", source=s, reuse=self.binding["id"])["runs"]
        ab = table("A,4\nB,4")
        note = dm.source("指摘", "Aだけは転記が違う", "user")
        issue = dm.report_error(run=ab[0]["id"], source=note["id"], quote="Aだけ", question="正しい本数は？")
        a, b, c = table("A,4\nB,4\nC,6")
        self.assertEqual(a["output"]["reason"], "disputed_case")
        self.assertEqual(b["output"]["result"], 8)
        with self.assertRaisesRegex(Problem, "different_case"):
            dm.correct_input(issue["id"], c["id"])
        replacement = table("A,6")[0]
        self.assertIsNone(replacement["output"]["result"])
        fixed = dm.correct_input(issue["id"], replacement["id"])
        self.assertEqual(fixed["output"]["result"], 12)
        self.assertFalse(Domain(self.path).inspect()["issues"])
        self.assertEqual(table("A,4")[0]["output"]["reason"], "superseded_input")
        self.assertEqual(dm.history(ab[0]["id"])["data"]["output"]["result"], 8)
        amendment = dm.history(replacement["id"])["data"]["source"]
        dm.withdraw(amendment, "訂正票の出所が違う")
        self.assertEqual(table("A,6")[0]["output"]["reason"], "disputed_case")
        self.assertEqual(table("B,6")[0]["output"]["result"], 12)
        again = table("A,4")[0]
        dm.correct_input(issue["id"], again["id"])
        self.assertEqual(table("A,4")[0]["output"]["result"], 8)
        self.assertEqual(table("A,6")[0]["output"]["reason"], "superseded_input")
        dm.withdraw(dm.history(again["id"])["data"]["source"], "訂正原票の差替")
        same = table("A,4")[0]
        dm.correct_input(issue["id"], same["id"])
        self.assertEqual(table("A,4")[0]["output"]["result"], 8)

    def test_reordered_items_stay_disputed(self):
        dm = self.dm
        replay(dm, story("market"))
        rows = [{"store_code": "A", "box_count": 7, "action": "受取"},
                {"store_code": "B", "box_count": 8, "action": "受取"}]
        run = dm.run_case(version="p2", inputs={"items": rows})
        ref = dm.source("指摘", "照合が必要", "user")
        dm.report_error(run=run["id"], source=ref["id"], quote="照合", question="店舗は？")
        out = dm.run_case(version="p2", inputs={"items": rows[::-1]})
        self.assertEqual(out["output"]["reason"], "disputed_case")

    def test_unreviewed_revision_pauses_old_rule_and_requires_evidence(self):
        self.prepare()
        dm = self.dm
        case = dict(version="p2", inputs={"n": 4})
        old = dm.run_case(**case)
        src = dm.source("配点表 第2版", "第1版は廃止。これ以降はすべて本数の3倍とする。")
        held = Domain(self.path).run_case(**case)
        self.assertEqual(held["output"]["reason"], "pending_revision")
        self.assertIn(src["id"], held["output"]["sources"])
        self.assertEqual(dm.history(old["id"])["data"]["output"]["result"], 8)
        update = draft()
        update["base"] = "p2"
        self.assertEqual(dm.propose_model(**update)["checks"]["error"], "unaddressed_revision")
        dm.withdraw(src["id"], "誤配のため撤回")
        self.assertEqual(dm.run_case(**case)["output"]["result"], 8)

    def test_numerical_conflict_dismissal_and_explicit_scope(self):
        self.prepare()
        dm = self.dm
        ref = dm.source("対話", "得点は本数の3倍", "user")
        self.assertIn("pending_revision", ref)
        dm.dismiss_revision(ref["id"], "別業務の説明だったと確認")
        self.assertNotIn("revisions", dm.inspect())
        dm.scope_revision(ref["id"], "本数5だけ再確認", {"match": {"n": 5}})
        with self.assertRaisesRegex(Problem, "invalid_revision_scope"):
            dm.scope_revision(ref["id"], "不正な型", {"match": {"n": "5"}})
        self.assertEqual(dm.run_case(version="p2", inputs={"n": 4})["output"]["result"], 8)
        self.assertEqual(dm.run_case(version="p2", inputs={"n": 5})["output"]["reason"], "pending_revision")
        self.assertEqual(dm.run_case(version="p2", inputs={})["output"]["reason"], "pending_revision")

    def test_dated_change_requires_a_case_inside_the_effective_period(self):
        dm = self.dm
        dm.source("配点", "全日得点は本数の2倍")
        arg = draft()
        arg["model"]["inputs"].append({"name": "day", "type": "date", "meaning": "取引日"})
        for t in arg["tests"]:
            t["input"].update(day="2026-01-01")
        dm.propose_model(**arg)
        checked(dm, {"n": 4, "day": "2026-02-28"})
        policy = "改訂。3月1日から31日まで3倍。ほかの日は2倍のまま。"
        ref = dm.source("改訂版", policy)
        dm.scope_revision(ref["id"], "日付を確認", {"date_field": "day", "from": "2026-03-01",
                                                      "through": "2026-03-31"})
        def run(day, version="p2"):
            return dm.run_case(version=version, inputs={"n": 4, "day": day})["output"]["result"]
        dates = ["2026-02-28", "2026-03-01", "2026-03-31", "2026-04-01"]
        self.assertEqual([run(d) for d in dates], [8, None, None, 8])
        self.assertIsNone(run(None))
        arg.update(base="p2", reason="3月の改訂を適用")
        arg["model"]["rules"].append(dict(id="march", claim=policy, citations=[dict(source=ref["id"], quote=policy)]))
        inside = "[day] BETWEEN '2026-03-01' AND '2026-03-31'"
        arg["model"]["sql"] = f"SELECT n*iif({inside},3,2) AS result, iif({inside},'march','r') AS basis FROM job"
        arg["tests"] = [dict(id="march" + str(i), input={"n": 2, "day": d}, expect=dict(result=6, basis="march"))
                        for i, d in enumerate(dates[1:3])]
        correct_sql = arg["model"]["sql"]
        arg["model"]["sql"] = correct_sql.replace("2026-03-31", "2026-04-01")
        leak = dm.propose_model(**arg)
        self.assertEqual(leak["checks"].get("error"), "outside_revision_scope")
        self.assertEqual(len(leak["checks"]["outside"]), 1)
        self.assertEqual(dm.changes()["outside"], leak["checks"]["outside"])
        self.assertEqual(dm.inspect()["active"]["id"], "p2")
        arg["model"]["sql"] = correct_sql
        version = dm.propose_model(**arg)["id"]
        with self.assertRaisesRegex(Problem, "revision_examples_required"):
            checked(dm, {"n": 7, "day": "2026-04-01"}, 14)
        checked(dm, {"n": 7, "day": "2026-03-01"}, 21)
        self.assertEqual([run(d, version) for d in dates], [8, 12, 12, 8])
        self.assertFalse(dm.inspect().get("revisions"))

    def test_anonymous_corrections_need_an_explicit_link(self):
        self.prepare()
        dm = self.dm
        old = dm.run_case(version="p2", inputs={"n": 1})
        source = dm.source("指摘", "訂正が必要", "user")
        issue = dm.report_error(run=old["id"], source=source["id"], quote="訂正", question="何本？")
        ref = dm.source("回答", "正しくは4本", "user")
        args = dict(version="p2", inputs={"n": 4}, source=ref["id"], origins=[dict(field="n", quote="4本")])
        unlinked = dm.run_case(**args)
        with self.assertRaisesRegex(Problem, "unlinked_correction"):
            dm.correct_input(issue["id"], unlinked["id"])
        updated = dm.run_case(**args, correction_for=issue["id"])
        self.assertEqual(updated["status"], "held")
        self.assertEqual(dm.correct_input(issue["id"], updated["id"])["output"]["result"], 8)

    def test_partial_numeric_quote_is_not_a_quantity(self):
        self.prepare()
        for body, quote in (("13本", "3本"), ("ー１３本", "３本"), ("−3本", "3本"),
                            ("3.25本", "3"), ("3,000本", "3"), ("30本", "3")):
            ref = self.dm.source("対話", body, "user")
            run = self.dm.run_case(version="p2", source=ref["id"], inputs={"n": 3},
                                   origins=[dict(field="n", quote=quote)])
            self.assertEqual(run["output"].get("reason"), "unconfirmed_mapping", body)

    def test_adding_or_retiring_private_checks_invalidates_old_review(self):
        dm = self.dm
        dm.source("規定", "得点は本数の2倍")
        dm.propose_model(**draft())
        token = dm.review()["token"]
        verdict = dm.verify_example("p2", token, {}, None)
        self.assertTrue(verdict["matched"])
        with self.assertRaisesRegex(Problem, "review_token_mismatch"):
            dm.adopt("p2", token)
        with self.assertRaisesRegex(Problem, "independent_example_required"):
            dm.adopt("p2", dm.review()["token"])
        dm.verify_example("p2", dm.review()["token"], {"n": 3}, 5)
        with self.assertRaisesRegex(Problem, "already_checked"):
            dm.verify_example("p2", dm.review()["token"], {"n": 3}, 6)
        dm.retire_example("v2", "入力の誤記を確認し別の例を用意")
        checked(dm, {"n": 4}, 8)

    def test_review_and_reuse_are_invalidated_by_scope_and_remapping(self):
        self.prepare()
        dm = self.dm
        def src(note):
            return dm.source("表.csv", note + "\n案件,本数,他\nA,4,5")["id"]
        def propose(source, column):
            return dm.run_table(version="p2", source=source, key="案件", columns={"n": column}, header_row=2)
        first = src("倉庫1")
        old = propose(first, "他")
        initial = confirmed(dm, propose(first, "本数"))
        with self.assertRaisesRegex(Problem, "stale_mapping"):
            dm.review_mapping(old["id"])
        with self.assertRaisesRegex(Problem, "changed_headers"):
            dm.run_table(version="p2", reuse=initial["id"], source=src("倉庫2"))
        confirmed(dm, propose(first, "他"))
        with self.assertRaisesRegex(Problem, "obsolete_binding"):
            dm.run_table(version="p2", reuse=initial["id"], source=src("倉庫1"))
