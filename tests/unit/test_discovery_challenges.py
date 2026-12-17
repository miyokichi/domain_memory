"""Suggested inputs must be distinct, unlabelled and confined to local review."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

from scripts.discovery.challenges import suggest
from scripts.discovery.common import encode
from scripts.discovery.domain import Domain
from scripts.discovery.engine import input_problem
from scripts.discovery.independent import signature
from scripts.discovery.mcp import invoke
from scripts.discovery.present import review_text
from test_discovery_verify import draft


class Challenges(unittest.TestCase):
    def test_no_self_approval_or_publication_of_operator_inputs(self):
        with tempfile.TemporaryDirectory() as directory:
            dm = Domain(Path(directory) / "synthetic.sqlite3")
            dm.source("合成", "本数の2倍。扱えるのは18本まで。")
            args = draft()
            args["model"]["inputs"][0].update(max=18)
            args["model"]["rules"][0]["citations"][0]["quote"] += "。扱えるのは18本まで。"
            dm.propose_model(**args)
            head = dm.history()["head"]
            info = dm.review()
            check = info["independent"]
            self.assertFalse(check["ready"])
            self.assertIn("未検査の入力例", review_text(info, dm.inspect()))
            self.assertEqual(len(check["suggestions"]), 17)
            self.assertEqual(set(check["suggestions"][0]), {"input", "reason"})
            self.assertEqual(dm.history()["head"], head)
            sample = check["suggestions"][0]["input"]
            result = dm.verify_example(info["version"], info["token"], sample, sample["n"]*2)
            self.assertTrue(result["matched"])
            after = dm.review()["independent"]
            self.assertEqual(len(after["suggestions"]), 16)
            self.assertNotIn(sample, [s["input"] for s in after["suggestions"]])
            for tool, arg in (("inspect_domain", {}), ("domain_history", {"event": info["version"]})):
                self.assertNotIn("suggestions", encode(invoke(dm, tool, arg)))
                self.assertNotIn("independent", encode(invoke(dm, tool, arg)))

    def test_variations_use_only_definitions_citations_and_existing_inputs(self):
        args = draft()
        model = args["model"]
        model["rules"][0]["citations"][0]["quote"] = "４０本から条件が異なる"
        original = deepcopy(args)
        a = suggest(model, args["tests"], [])
        self.assertEqual(original, args)
        self.assertIn(40, [p["input"]["n"] for p in a])
        changed = dict(model, sql="invalid", purpose="別の目的")
        b = suggest(changed, [{"input": t["input"]} for t in args["tests"]], [])
        self.assertEqual(a, b)
        self.assertEqual(len(a), len({signature(c["input"]) for c in a}))

    def test_dates_empty_optional_fields_and_bounds(self):
        model = draft()["model"]
        model["inputs"] = [dict(name="day", type="date", meaning="適用日", optional=True),
                           dict(name="n", type="number", meaning="個数", optional=True)]
        model["rules"][0]["citations"][0]["quote"] = "0001-01-01 9999-12-31 2028-02-29 2027-02-29"
        cases = [dict(input=dict(day=" ", n="")), dict(input=dict(day="2027-12-01", n=0.25))]
        options = suggest(model, cases, [])
        self.assertIn("2028-02-29", [c["input"].get("day") for c in options])
        self.assertTrue(all(not input_problem(model, c["input"]) for c in options))

    def test_unseen_multirow_quantities_and_no_permutation_duplicates(self):
        model = draft()["model"]
        model.update(items=model["inputs"], inputs=[], min_items=1)
        tests = [dict(input=dict(items=[dict(n=v)])) for v in (1, 7)]
        first = suggest(model, tests, [])
        self.assertEqual(first[0]["input"]["items"], [{"n": 1}, {"n": 7}])
        reverse = [{"input": {"items": [{"n": 7}, {"n": 1}]}}]
        remaining = suggest(model, tests, reverse)
        self.assertTrue(all(signature(p["input"]) != signature(reverse[0]["input"]) for p in remaining))
        self.assertTrue(all(not input_problem(model, p["input"]) for p in remaining))
