from contextlib import closing
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from demo_learning import experiment, train, write_results, DATA
from src.domain_memory.demo import query
from src.domain_memory.evaluation import compare_cases, score, classify, metrics
from src.domain_memory.memory import Memory, diagnosis_report
from src.domain_memory.server import read


class EvaluationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = experiment()
        cls.rows = {r["id"]: r for r in cls.report["final"]["cases"]}
        cls.cases = read(DATA / "final" / "cases.json")

    def test_h01_to_h03_same_inputs_and_provenance(self):
        for key, source, location, result, margin in (
            ("H01", "lot-Z.xlsx", "評価!M12", "OK", 5),
            ("H02", "lot-Y.xlsx", "評価!J21", "NG", -2),
        ):
            row = self.rows[key]
            self.assertEqual(row["before"]["result"], "UNKNOWN")
            answer = row["after"]
            self.assertTrue(answer["correct"] and answer["evidence_match"])
            self.assertEqual((answer["result"], float(answer["margin_nm"])), (result, margin))
            self.assertEqual((answer["cell"]["source"], answer["cell"]["location"]), (source, location))
            self.assertEqual(answer["binding"]["source"], "new.xlsx")
            self.assertEqual(answer["binding"]["location"], "評価!G8")
            self.assertFalse(answer["question_proposed"])
        held = self.rows["H03"]
        self.assertEqual(held["classification"], "適切な保留")
        self.assertEqual(held["after"]["next_action"], "retrieve_measurement")
        self.assertEqual(held["after"]["selected"], [])

    def test_no_holdout_sources_in_training_or_approval(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "experiment.sqlite3"
            train(path)
            with closing(Memory(path, readonly=True)) as m:
                dump = "\n".join(m.db.iterdump())
                for group in ("final", "phase3"):
                    for case in read(DATA / group / "cases.json"):
                        for cell in case["query"]["cells"]:
                            self.assertNotIn(cell["source"], dump)
                self.assertEqual(m.version()[0], 4)

    def test_holdout_files_are_first_opened_after_publication(self):
        opened = []
        def tracked_train(path):
            info = train(path)
            opened.append("published")
            return info

        def track_open(path, *args, **kwargs):
            if path.parent.name in ("final", "phase3"):
                opened.append(path.parent.name)
            return original_open(path, *args, **kwargs)

        original_open = Path.open
        with patch.object(Path, "open", track_open), patch("demo_learning.train", tracked_train):
            experiment()
            self.assertEqual(opened, ["published", "final", "phase3"])

    def test_t10_effective_dates_and_immutable_history(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "experiment.sqlite3"
            train(path)
            with closing(Memory(path)) as m:
                for day, expected, rev in (("2026-05-31", "OK", "A"), ("2026-06-01", "NG", "B")):
                    answer = m.check(query("205", day, layout="L2"))
                    self.assertEqual((answer["result"], answer["rule"]["revision"]), (expected, rev))
                history = m.db.execute("SELECT * FROM decisions").fetchall()
                self.assertTrue(list(m.impact()))
                self.assertEqual(history, m.db.execute("SELECT * FROM decisions").fetchall())

    def test_zero_denominators_and_counts(self):
        for rate in metrics([]).values():
            self.assertEqual(rate["denominator"], 0)
            self.assertIsNone(rate["rate"])
        summary = self.report["final"]
        self.assertEqual(summary["metrics"]["transfer"]["numerator"], 3)
        self.assertEqual(summary["metrics"]["regression"]["numerator"], 0)
        self.assertEqual(summary["after"]["actual_questions"], 0)
        self.assertGreater(summary["after"]["proposals"], 0)

    def test_misapplication_is_also_counted_as_loss_of_a_correct_case(self):
        row = deepcopy(self.rows["H04"])
        wrong = diagnosis_report(self.report["models"]["after"], row["query"], 4)
        wrong["binding"] = dict(wrong["binding"], source="new.xlsx")
        row["after"] = score(row, wrong)
        self.assertEqual(classify(row["before"], row["after"]), "誤適用")
        rates = metrics([row])
        for key in ("regression", "misapplication"):
            self.assertEqual(rates[key]["rate"], 1)
        self.assertIsNone(rates["transfer"]["rate"])
        self.assertIsNone(rates["resolution"]["rate"])
        self.assertIsNone(rates["appropriate_hold"]["rate"])

    def test_hold_requires_correct_cause_and_action(self):
        case = self.cases[2]
        trace = diagnosis_report(self.report["models"]["after"], case["query"], 4)
        for key in ("diagnosis", "next_action"):
            self.assertFalse(score(case, dict(trace, **{key: "wrong"}))["correct"])

    def test_wrong_evidence_or_selection_cannot_count_as_success(self):
        case = self.cases[0]
        trace = diagnosis_report(self.report["models"]["after"], case["query"], 4)
        good = score(case, trace)
        for field in ("rule", "cell", "binding"):
            wrong = deepcopy(trace)
            wrong[field] = dict(wrong[field], source="unrelated.xlsx")
            scored = score(case, wrong)
            self.assertFalse(scored["correct"])
            self.assertEqual(classify(good, scored), "誤適用")
        wrong = deepcopy(trace)
        wrong["candidates"][0]["reason"] = "selected"
        self.assertFalse(score(case, wrong)["correct"])
        wrong = dict(trace, result="NG")
        self.assertEqual(classify(good, score(case, wrong)), "退行")

    def test_usage_is_optional_and_never_inferred_from_selection(self):
        case = deepcopy(self.cases[0])
        case.pop("usage")
        trace = diagnosis_report(self.report["models"]["after"], case["query"], 4)
        answer = score(case, trace)
        self.assertEqual([r["usage"] for r in answer["candidates"]], ["unknown", "unknown"])
        self.assertTrue(answer["correct"])
        case["usage"] = ["allowed", "forbidden"]
        answer = score(case, trace)
        self.assertTrue(answer["misapplied"])
        self.assertFalse(answer["candidates"][0]["selected"])
        self.assertEqual(answer["candidates"][0]["usage"], "allowed")

    def test_blind_queries_and_reproducible_outputs(self):
        inputs = []
        def predict(q, version):
            inputs.append(deepcopy(q))
            self.assertNotIn("usage", q)
            self.assertNotIn("expect", q)
            return diagnosis_report(self.report["models"]["before" if version == 3 else "after"], q, version)
        compare_cases(self.cases, predict, 3, 4)
        for case in self.cases:
            self.assertEqual(inputs.count(case["query"]), 2)
        self.assertEqual(self.report, experiment())
        with TemporaryDirectory() as tmp:
            write_results(self.report, Path(tmp))
            self.assertEqual(read(Path(tmp) / "evaluation.json"), self.report)
            self.assertIn("H01", (Path(tmp) / "comparison.md").read_text(encoding="utf-8"))

    def test_phase3_remains_separate_and_unresolved(self):
        rows = self.report["phase3"]["cases"]
        self.assertEqual(len(rows), 3)
        for row in rows:
            self.assertEqual(row["classification"], "維持（未解決）")
            self.assertEqual(row["after"]["diagnosis"], "ambiguous_input")
            self.assertNotIn(row["id"], self.rows)
