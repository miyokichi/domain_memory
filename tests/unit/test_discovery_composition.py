"""Guided first drafts, explicit shape contracts and SQL-only repairs."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.discovery import composition as guide
from scripts.discovery.common import Problem, decode, encode
from scripts.discovery.domain import Domain
from scripts.discovery.engine import calculate, check_shape
from scripts.discovery.impact import difference
from scripts.discovery.present import model_lines


class FirstDraft(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dm = Domain(Path(tmp.name) / "test.db")
        self.dm.source("窓口", "受領数は0以上の整数。伝票の全明細の受領数を合計する。")
        self.plan = dict(purpose="伝票別の個数", result="integer", table="items",
                         fields=[dict(label="受領数", type="integer", min=0, unit="個")])
        self.formula = dict(claim="全ての行を足す", scope="1行以上", expression="SUM(col1)")
        self.examples = dict(examples=[dict(input=dict(items=[dict(col1=i), dict(col1=4)]),
                                           result=i+4) for i in (0, 3, 7)])

    def build(self):
        queries, meta = guide.requests(self.dm.inspect(), self.plan)
        return guide.submission(self.plan, meta, self.formula, self.examples)["arguments"]

    def test_empty_and_missing_details_have_distinct_outcomes(self):
        args = self.build()
        model = args["model"]
        self.assertIn("明細は1行以上", "".join(model_lines(model)))
        self.assertEqual(calculate(model, {}), {"field": "items", "result": None, "reason": "missing_input"})
        self.assertEqual(calculate(model, {"items": []}),
                         {"field": "items", "result": None, "reason": "insufficient_items"})
        self.assertEqual(calculate(model, {"items": [{"col1": 0}]})["result"], 0)
        report = self.dm.propose_model(**args)
        self.assertEqual(report["status"], "candidate")
        self.assertIn("min_items", report["checks"]["missing_checked"])
        self.assertIsNone(self.dm.inspect()["active"])
        model["min_items"] = 2
        self.assertEqual(calculate(model, {"items": [{"col1": 0}]})["reason"], "insufficient_items")
        self.assertEqual(calculate(model, self.examples["examples"][0]["input"])["result"], 4)

    def test_limits_and_legacy_empty_case(self):
        model = self.build()["model"]
        for count in (-1, True, "1", None, 1.0, 201):
            with self.subTest(count=count), self.assertRaisesRegex(Problem, "invalid_min_items"):
                check_shape(dict(model, min_items=count))
        with self.assertRaisesRegex(Problem, "invalid_min_items"):
            check_shape(dict(model, inputs=model["items"], items=[]))
        legacy = dict(model, sql="SELECT COUNT(*) AS result, 'r' AS basis FROM items")
        del legacy["min_items"]
        check_shape(legacy)
        self.assertEqual(calculate(legacy, {"items": []})["result"], 0)
        self.assertFalse(difference(legacy, dict(legacy, min_items=0)))
        self.assertEqual(difference(legacy, dict(legacy, min_items=2)),
                         [dict(group="min_items", name="", before=0, after=2)])

    def test_no_invented_answers_even_with_unrelated_attachments(self):
        self.dm.source("追記", "加点の条件は担当者に確認してください。")
        self.dm.source("別紙", "提出先は北の窓口。")
        self.dm.source("担当者の回答", "加点なし", "relay")
        with self.assertRaisesRegex(Problem, "need_answer"):
            guide.requests(self.dm.inspect(), self.plan)
        self.dm.source("担当者の回答", "今回は加点しません。", "user")
        queries, _ = guide.requests(self.dm.inspect(), self.plan)
        self.assertEqual(queries[0][1], queries[1][1])
        self.assertIn("今回は加点しません", queries[1][1])
        self.assertNotIn("SUM(col1)", queries[1][1])
        self.dm.source("さらに追記", "上限は責任者に聞いてください。")
        with self.assertRaisesRegex(Problem, "need_answer"):
            guide.requests(self.dm.inspect(), self.plan)

    def test_one_or_more_grouped_examples_required(self):
        for t in self.examples["examples"]:
            t["input"]["items"].pop()
        with self.assertRaisesRegex(Problem, "need_detail_example"):
            self.build()
        self.examples["examples"][0]["input"]["items"].append({"col1": 4})
        self.assertEqual(len(self.build()["tests"]), 3)

    def test_result_type_is_also_checked_on_future_cases(self):
        self.formula["expression"] = "CASE WHEN SUM(col1)=40 THEN 'forty' ELSE SUM(col1) END"
        args = self.build()
        self.assertEqual(args["model"]["result_type"], "integer")
        self.assertEqual(self.dm.propose_model(**args)["status"], "candidate")
        data = {"items": [{"col1": 40}]}
        with self.assertRaisesRegex(Problem, "wrong_result_type"):
            calculate(args["model"], data)
        with self.assertRaisesRegex(Problem, "wrong_result_type"):
            check_shape(dict(args["model"], result_type="boolean"))
        self.examples["examples"][0]["result"] = True
        with self.assertRaisesRegex(Problem, "wrong_result_type"):
            self.build()

    def test_never_guess_calculation_result_or_replace_wrong_type(self):
        samples = self.examples["examples"]
        samples[0]["calcation"] = "明細の和"
        parsed = guide.read_part(encode(self.examples), "examples")
        self.assertEqual(parsed["examples"][0]["calculation"], "明細の和")
        samples[0]["calculation"] = "別の内容"
        with self.assertRaisesRegex(Problem, "unexpected_keys"):
            guide.read_part(encode(self.examples), "examples")
        del samples[0]["calculation"], samples[0]["result"]
        with self.assertRaisesRegex(Problem, "missing_keys"):
            guide.read_part(encode(self.examples), "examples")
        with self.assertRaisesRegex(Problem, "unexpected_keys"):
            guide.read_part(encode(dict(self.formula, question="不明")), "formula")

    def test_output_and_metadata_cannot_be_silently_changed_by_repair(self):
        self.formula["expression"] += "+1"
        self.dm.propose_model(**self.build())
        review = self.dm.review()
        initial = deepcopy(review["arguments"])
        with self.assertRaisesRegex(Problem, "quote_not_found"):
            guide.repair_query(review, "1点を加える")
        with self.assertRaisesRegex(Problem, "stale_candidate"):
            guide.repair_query(dict(review, current=False), "")
        _, data = guide.repair_query(review, "合計する")
        self.assertNotIn("independent", decode(data))
        sql = "SELECT SUM(col1) AS result, 'r' AS basis FROM items"
        with self.assertRaisesRegex(Problem, "unexpected_keys"):
            guide.corrected(review, encode(dict(sql=sql, tests=[])), "")
        with self.assertRaisesRegex(Problem, "unchanged_sql"):
            guide.corrected(review, encode(dict(sql=initial["model"]["sql"])), "")
        replacement = guide.corrected(review, encode(dict(sql=sql)), "合計する")["arguments"]
        self.assertEqual(initial, review["arguments"])
        self.assertEqual(replacement["model"], dict(initial["model"], sql=sql))
        self.assertEqual(replacement["tests"], initial["tests"])
        self.assertEqual(self.dm.propose_model(**replacement)["status"], "candidate")

    def test_stale_or_ambiguous_field_choices(self):
        state = self.dm.inspect()
        prior = guide.stamp(state)
        fields = [dict(label="区分", type="text", choices=["甲", "乙"])]
        with self.assertRaisesRegex(Problem, "ungrounded_choice"):
            guide.requests(state, dict(self.plan, fields=fields))
        self.dm.source("区分名", "甲・乙")
        self.assertNotEqual(prior, guide.stamp(self.dm.inspect()))
        parsed, columns = guide.parse_plan(encode(dict(self.plan, fields=fields)))
        self.assertEqual(columns[0]["meaning"], "区分")
        self.assertEqual(parsed["fields"], fields)
        with self.assertRaisesRegex(Problem, "duplicate_field_label"):
            guide.parse_plan(dict(self.plan, fields=fields*2))
        with self.assertRaisesRegex(Problem, "invalid_draft"):
            guide.parse_plan(dict(self.plan, table="external"))
