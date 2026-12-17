from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest

from scripts.discovery.common import Problem, encode
from scripts.discovery.domain import Domain
from scripts.discovery.learner import parse_action
from scripts.discovery.present import review_text
from test_discovery_verify import ask, draft


class ModelLifecycle(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.path = Path(work.name) / "store.sqlite3"
        self.dm = Domain(self.path)
        self.dm.source("合成", "規定\n得点は本数の2倍")

    def adopt(self):
        version = self.dm.propose_model(**draft())["id"]
        review = self.dm.review(version)
        self.assertTrue(review["report"]["passed"])
        self.dm.verify_example(version, review["token"], {"n": 11}, 22)
        self.dm.adopt(version, self.dm.review()["token"])
        return version

    def test_approval_boundary_and_concurrent_new_material(self):
        version = self.dm.propose_model(**draft())["id"]
        review = self.dm.review()
        with self.assertRaisesRegex(Problem, "no_adopted_model"):
            self.dm.run_case(version=version, inputs={"n": 2})
        self.assertEqual(Domain(self.path).inspect()["pending"]["id"], version)
        with self.assertRaisesRegex(Problem, "review_token_mismatch"):
            self.dm.adopt(version, "fake")
        Domain(self.path).source("変更", "この資料の内容は保留")
        with self.assertRaisesRegex(Problem, "stale_candidate"):
            self.dm.adopt(version, review["token"])
        self.assertIsNone(self.dm.inspect()["active"])
        bad = draft()
        bad["model"]["rules"][0]["citations"][0]["quote"] = "架空引用"
        self.assertEqual(self.dm.propose_model(**bad)["checks"]["error"], "quote_not_found")
        review = self.dm.review()
        with self.assertRaisesRegex(Problem, "failed_checks"):
            self.dm.adopt(review["version"], review["token"])

    def test_reopen_then_withdrawal_leaves_old_decision(self):
        version = self.adopt()
        dm = Domain(self.path)
        self.assertEqual(dm.inspect()["active"]["id"], version)
        body = dict(version=version, inputs={"n": 3})
        run = dm.run_case(**body)
        self.assertEqual(run["output"]["result"], 6)
        self.assertEqual(run["rules"][0]["citations"][0]["line"], 2)
        dm.withdraw("s1", "新しい版を確認中")
        self.assertEqual(dm.run_case(**body)["output"]["reason"], "withdrawn_evidence")
        self.assertEqual(dm.history(run["id"])["data"]["output"]["result"], 6)
        with self.assertRaisesRegex(Problem, "stale_version"):
            dm.run_case(version="p999", inputs={"n": 1})

    def test_source_mapping_invalid_and_missing(self):
        version = self.adopt()
        source = self.dm.source("案件", "３本 12箱", "user")["id"]
        arg = dict(version=version, inputs={"n": 3}, source=source)
        with self.assertRaisesRegex(Problem, "missing_origins"):
            self.dm.run_case(**arg, origins=[])
        with self.assertRaisesRegex(Problem, "quote_not_found"):
            self.dm.run_case(**arg, origins=[dict(field="n", quote="3本")])
        out = self.dm.run_case(**arg, origins=[dict(field="n", quote="３本")])
        self.assertEqual(out["output"]["result"], 6)
        arg["inputs"]["n"] = 2
        hold = self.dm.run_case(**arg, origins=[dict(field="n", quote="12箱")])
        self.assertEqual(hold["output"]["reason"], "unconfirmed_mapping")
        arg["inputs"]["n"] = 12
        hold = self.dm.run_case(**arg, origins=[dict(field="n", quote="３本 12箱")])
        self.assertEqual(hold["output"]["reason"], "unconfirmed_mapping")
        self.assertEqual(self.dm.run_case(version=version, inputs={})["output"]["reason"], "missing_input")

    def test_withdrawn_quotations_are_not_resent_in_learner_views(self):
        version = self.adopt()
        dm = self.dm
        table = dm.source("原票.csv", "番号,本数\na,3")["id"]
        preview = dm.run_table(version=version, source=table, columns={"n": "本数"}, key="番号")
        current = dm.review_mapping(preview["id"])
        batch = dm.confirm_mapping(current["id"], current["token"])
        term = "本数の2倍"
        note = "出典の再確認を希望する"
        source = dm.source("照会", note, "user")["id"]
        dm.report_error(run=batch["runs"][0]["id"], source=source, quote=note, question="転記誤り？")
        query = ask()
        query["observations"][0]["quote"] = term
        dm.ask_user(**query)
        dm.withdraw("s1", "原本を差し替える")
        dm.withdraw(source, "照会の取り下げ")
        state = dm.inspect(for_learner=True)
        self.assertIn("s1", state["active"]["withdrawn"])
        self.assertNotIn(term, encode(state))
        self.assertNotIn(term, encode(dm.inspect(for_learner=True, table=table)))
        self.assertNotIn(note, encode(state))
        self.assertNotIn(term, encode(dm.preview_message("見直しを依頼")))
        later = dm.run_table(version=version, source=table, reuse=batch["id"])
        self.assertNotIn(term, encode(later))
        self.assertEqual(later["runs"][0]["output"]["reason"], "withdrawn_evidence")
        self.assertIn(term, encode(dm.history(version)))
        self.assertIn(note, encode(dm.history(source)))

    def test_withdrawing_a_source_hides_the_dependent_draft_from_the_next_turn(self):
        self.dm.propose_model(**draft())
        self.dm.withdraw("s1", "誤添付")
        pending = self.dm.inspect(for_learner=True)["pending"]
        self.assertNotIn("model", pending)
        self.assertEqual(pending["withdrawn"], ["s1"])
        self.assertIn("model", self.dm.inspect()["pending"])

    def test_counterexample_pauses_case_only_and_input_correction_keeps_rule(self):
        version = self.adopt()
        case = dict(version=version, inputs={"n": 1})
        run = self.dm.run_case(**case)
        source = self.dm.source("対話", "本数は3でした", "user")["id"]
        issue = self.dm.report_error(run=run["id"], source=source, quote="本数は3でした", question="転記誤り？")
        self.assertEqual(Domain(self.path).run_case(**case)["output"]["reason"], "disputed_case")
        other = self.dm.run_case(version=version, inputs={"n": 3})
        self.assertEqual(other["output"]["result"], 6)
        with self.assertRaisesRegex(Problem, "need_new_sourced_case"):
            self.dm.correct_input(issue["id"], other["id"])
        replacement = self.dm.run_case(version=version, inputs={"n": 3}, source=source,
                                       correction_for=issue["id"],
                                       origins=[dict(field="n", quote="本数は3")])
        self.dm.correct_input(issue["id"], replacement["id"])
        self.assertEqual(self.dm.run_case(**case)["output"]["result"], 2)
        self.assertEqual(self.dm.inspect()["active"]["id"], version)
        self.assertFalse(self.dm.inspect()["issues"])

    def test_question_and_constrained_action_recovery(self):
        self.assertEqual(parse_action(encode(ask())), dict(action="ask_user", arguments=ask()))
        with self.assertRaises(Problem):
            parse_action(encode(dict(action="adopt", arguments={})))
        version = self.adopt()
        self.dm.ask_user(**ask())
        self.assertEqual(self.dm.run_case(version=version, inputs={"n": 1})["output"]["reason"],
                         "open_question")
        with self.assertRaisesRegex(Problem, "already_asked"):
            self.dm.ask_user(**ask())

    def test_ordered_writes_and_detect_modified_entry(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            ids = list(pool.map(lambda i: Domain(self.path).source("資料", str(i))["id"], range(12)))
        self.assertEqual(len(set(ids)), 12)
        self.assertEqual(len(self.dm.history()["events"]), 13)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE events SET body='{}' WHERE seq=1")
        with self.assertRaisesRegex(Problem, "history_changed"):
            self.dm.inspect()

    def test_impact_finds_changes_outside_model_generated_tests(self):
        version = self.adopt()
        old = self.dm.run_case(version=version, inputs={"n": 99})
        self.dm.run_case(version=version, inputs={"n": 2})
        arg = draft()
        arg.update(base=version, tests=[dict(id=f"new{i}", input={"n": i},
                                             expect=dict(result=2*i, basis="r")) for i in (3, 4)])
        arg["model"]["sql"] = "SELECT CASE n WHEN 99 THEN NULL ELSE n*2 END AS result, 'r' AS basis FROM job"
        rejected = self.dm.propose_model(**arg)
        self.assertEqual(rejected["checks"]["error"], "previous_case_error")
        arg["model"]["sql"] = "SELECT CASE n WHEN 99 THEN 0 ELSE n*2 END AS result, 'r' AS basis FROM job"
        details = self.dm.propose_model(**arg)["checks"]["impact"]
        self.assertEqual(details["checked"], 2)
        self.assertEqual([c["run"] for c in details["changes"]], [old["id"]])
        review = self.dm.review()
        self.assertIn("影響を確認", review_text(review, self.dm.inspect()))
        self.assertEqual(self.dm.history(old["id"])["data"]["output"]["result"], 198)
        self.dm.run_case(version=version, inputs={"n": 68})
        with self.assertRaisesRegex(Problem, "stale_candidate"):
            self.dm.adopt(review["version"], review["token"])

    def test_old_cases_stay_local_unless_they_are_relevant(self):
        version = self.adopt()
        def sourced_case(value):
            doc = self.dm.source("案件", f"再読テスト {value}本", "user")["id"]
            run = self.dm.run_case(version=version, inputs={"n": value}, source=doc,
                                   origins=[dict(field="n", quote=f"{value}本")])
            return doc, run["id"]
        first, run = sourced_case(71)
        second, _ = sourced_case(72)
        last, _ = sourced_case(73)
        complaint = self.dm.source("指摘", "冒頭の案件を再確認", "user")["id"]
        self.dm.report_error(run=run, source=complaint, quote="冒頭の案件を再確認", question="何が不足？")
        raw = encode(self.dm.inspect(for_learner=True))
        self.assertIn("再読テスト 71本", raw)
        self.assertNotIn("再読テスト 72本", raw)
        self.assertIn("再読テスト 73本", raw)
        self.assertIn("得点は本数の2倍", raw)
        self.assertIn("再読テスト 72本", self.dm.history(second)["data"]["text"])
        self.dm.withdraw(last, "取り下げ")
        self.assertNotIn("last_run", self.dm.inspect(for_learner=True))

    def test_operator_example_is_ephemeral(self):
        version = self.dm.propose_model(**draft())["id"]
        token = self.dm.review()["token"]
        head = self.dm.history()["head"]
        self.assertEqual(self.dm.check_example(version, token, {"n": 4})["result"], 8)
        self.assertEqual(self.dm.history()["head"], head)
        with self.assertRaisesRegex(Problem, "review_token_mismatch"):
            self.dm.check_example(version, "x", {"n": 2})
        self.assertIsNone(self.dm.inspect()["active"])

    def test_dismissed_material_returns_on_reopening_or_use_as_evidence(self):
        self.adopt()
        memo = self.dm.source("旧手引", "過去の記事。")["id"]
        self.dm.dismiss_revision(memo, "別の部署のもの")
        self.assertNotIn("過去の記事", encode(self.dm.inspect(for_learner=True)))
        self.assertIn("過去の記事", encode(self.dm.inspect()))
        self.dm.scope_revision(memo, "経緯の再検討", {})
        self.assertIn("過去の記事", encode(self.dm.inspect(for_learner=True)))
        self.dm.dismiss_revision(memo, "年代を再確認")
        question = ask()
        question.update(observations=[dict(source=memo, quote="過去の記事")])
        self.dm.ask_user(**question)
        self.assertIn("過去の記事。", encode(self.dm.inspect(for_learner=True)["sources"]))

    def test_change_signals_are_not_automatic_updates(self):
        version = self.adopt()
        note = self.dm.source("対話", "来月から一律3倍に変更します", "user")
        self.assertIn("pending_revision", note)
        self.assertEqual(self.dm.run_case(version=version, inputs={"n": 8})["status"], "held")
        self.dm.dismiss_revision(note["id"], "別の規定の例")
        self.assertEqual(self.dm.run_case(version=version, inputs={"n": 8})["output"]["result"], 16)
