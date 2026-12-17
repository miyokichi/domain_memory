"""Examples here exercise the interpreter boundary, not learning accuracy."""
import unittest

from scripts.discovery.common import Problem, decode
from scripts.discovery.engine import calculate, check_shape


def scalar(sql="SELECT x * 2 AS result, 'r' AS basis FROM job"):
    return dict(purpose="test", scope="synthetic", inputs=[dict(name="x", type="integer", meaning="input")],
                rules=[dict(id="r", claim="test", citations=[{}])], sql=sql)


class RuntimeTests(unittest.TestCase):
    def test_types_and_reason_codes(self):
        model = scalar()
        model["inputs"][0].update(min=0, max=10)
        check_shape(model)
        for case, reason in [({}, "missing_input"), ({"x": "1"}, "invalid_integer"),
                             ({"x": 0.5}, "invalid_integer"), ({"x": True}, "invalid_integer"),
                             ({"x": 11}, "out_of_scope"), ({"x": 3, "other": 2}, "unknown_input")]:
            self.assertEqual(calculate(model, case)["reason"], reason)
        self.assertEqual(calculate(model, {"x": 0}), {"result": 0, "basis": "r"})
        with self.assertRaises(Problem):
            decode('{"x": 1, "x": 2}')
        with self.assertRaises(Problem):
            decode('{"x": NaN}')

    def test_input_is_bound_and_not_coerced(self):
        m = scalar("SELECT x AS result, 'r' AS basis FROM job")
        m["inputs"][0]["type"] = "text"
        value = "O'Brien 朝"
        self.assertEqual(calculate(m, {"x": value})["result"], value)
        m["inputs"][0]["type"] = "date"
        self.assertEqual(calculate(m, {"x": "2027-02-29"})["reason"], "invalid_date")
        self.assertEqual(calculate(m, {"x": "2028-02-29"})["result"], "2028-02-29")

    def test_collection_aggregate_and_ambiguous_order(self):
        m = scalar("WITH s AS (SELECT sum(y) AS n FROM items) "
                   "SELECT x * n AS result, 'r' AS basis FROM job,s")
        m["items"] = [dict(name="y", type="integer", meaning="quantity")]
        check_shape(m)
        case = {"x": 2, "items": [{"y": 5}, {"y": 6}]}
        self.assertEqual(calculate(m, case)["result"], 22)
        m["sql"] = "SELECT y AS result, 'r' AS basis FROM items LIMIT 1"
        with self.assertRaisesRegex(Problem, "order_dependent_query"):
            calculate(m, case)
        m["sql"] = "SELECT y AS result, 'r' AS basis FROM items"
        with self.assertRaisesRegex(Problem, "expected_one_row"):
            calculate(m, case)
        case["items"][1]["y"] = None
        self.assertEqual(calculate(m, case)["field"], "items[1].y")

    def test_denies_other_databases_statements_and_non_business_results(self):
        for sql in [
            "UPDATE job SET x = 1",
            "WITH s AS (SELECT x FROM job) DELETE FROM job",
            "SELECT x AS result,'r' AS basis FROM job; SELECT 1",
            "SELECT 1 AS result, 'r' AS basis",
            "SELECT x AS result, 'bad' AS basis FROM job",
            "SELECT x/0 AS result,'r' AS basis FROM job",
            "SELECT x AS result, 'r' AS basis FROM job WHERE 0",
            "SELECT x AS result, x AS result, 'r' AS basis FROM job",
            "SELECT x AS result,'r' AS basis FROM job,sqlite_schema",
            "SELECT x+(SELECT count(*) FROM sqlite_master) AS result,'r' AS basis FROM job",
            "SELECT random()+x AS result,'r' AS basis FROM job",
            "SELECT x+rowid AS result,'r' AS basis FROM job",
            "SELECT zeroblob(x) AS result,'r' AS basis FROM job",
        ]:
            with self.subTest(sql=sql), self.assertRaises(Problem):
                model = scalar(sql)
                check_shape(model)
                calculate(model, {"x": 3})

    def test_scalar_subquery_over_a_named_cte(self):
        model = scalar("WITH stats AS (SELECT max(x) AS total FROM job) "
                       "SELECT (SELECT total FROM stats) AS result,'r' AS basis FROM stats")
        self.assertEqual(calculate(model, {"x": 7})["result"], 7)

    def test_instruction_budget(self):
        m = scalar("SELECT sum(a.y) AS result,'r' AS basis FROM items a, items b, items c, items d")
        m["items"] = [dict(name="y", type="integer", meaning="test")]
        with self.assertRaisesRegex(Problem, "query_rejected"):
            calculate(m, {"x": 1, "items": [{"y": 1}] * 100})
