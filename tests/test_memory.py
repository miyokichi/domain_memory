from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import sqlite3
import subprocess
import sys
import unittest
from src.domain_memory.demo import run, query, review, rule, test, suite, HEADER
from src.domain_memory.learn import contrast, learn_header
from src.domain_memory.memory import Memory, decide, apply
from src.domain_memory.server import read

EX = Path(__file__).resolve().parents[1] / "examples"


class Tests(unittest.TestCase):
    def setUp(self):
        self.m = Memory(":memory:")
        self.addCleanup(self.m.close)
        self.trace = run(self.m)
        self.v3 = self.m.version()[1]

    def test_three_versions(self):
        self.assertEqual([i["answer"]["result"] for i in self.trace["history"]], ["UNKNOWN","OK","NG"])
        self.assertEqual([i["decision_id"] for i in self.m.impact()], [1,2])
        self.assertEqual(decide(self.m.version(2)[1], query())["result"],"OK")

    def test_units_dates(self):
        for u in ("um","µm","μm"):
            a = decide(self.v3, query("0.210", "2026-06-01", u))
            self.assertEqual(a["result"],"OK")
        self.assertEqual(decide(self.v3, query("205", "2026-05-31"))["result"],"OK")
        self.assertEqual(decide(self.v3, query("205", "2026-06-01"))["result"],"NG")

    def test_unknown(self):
        for q in [query("nan"),query(""),query("-3"),query(unit="mm"),query("1e999"),
                  query(day="2026-02-30"),query(None),query(layout="other"),query(product="P2"),
                  query(stage="dep"),query(item="metal"),query(line="OLD"),query(line="")]:
            self.assertEqual(decide(self.v3, q)["result"],"UNKNOWN")

    def test_provenance(self):
        q = query()
        del q["cells"][1]["location"]
        self.assertEqual(decide(self.v3,q)["reason"], "invalid_input")
        q = query()
        q["cells"].append(q["cells"][1])
        self.assertEqual(decide(self.v3,q)["reason"],"ambiguous_measurement")

    def test_rule_provenance(self):
        with self.assertRaises(ValueError):
            self.m.propose(rule(3,150,"2026-06-01","wrong revision"))

    def test_regression(self):
        n = self.m.propose(rule(3,100,"2026-06-01","B"))["draft"]
        self.assertGreater(self.m.evaluate(n, suite(True))["regressions"], 0)
        with self.assertRaises(ValueError):
            self.m.approve(n,suite(True),"qa")
        self.assertEqual(self.m.version()[0],3)

    def test_stale(self):
        p = rule(3,215,"2026-06-01","B")
        drafts = [self.m.propose(p)["draft"] for _ in range(2)]
        cases = suite(True)
        cases[-1]["expect"]["result"] = "NG"
        self.m.approve(drafts[0],cases,"qa")
        with self.assertRaises(ValueError):
            self.m.approve(drafts[1],suite(True),"qa")

    def test_empty_or_irrelevant_regression(self):
        n = self.m.propose(rule(3,215,"2026-06-01","B"))["draft"]
        for suite_ in ([],suite(True)[:2]):
            with self.assertRaises(ValueError):
                self.m.approve(n,suite_,"qa")

    def test_wrong_evidence(self):
        snap = read(EX/"2_review.json")
        snap["log"][0]["text"] = "他の資料"
        with self.assertRaises(ValueError):
            self.m.import_review(snap)

    def test_hold(self):
        snap = read(EX/"2_review.json")
        snap["findings"][0]["status"] = "hold"
        self.assertEqual(self.m.import_review(snap)["ready"], [])

    def test_learning(self):
        self.assertEqual(learn_header(self.m, "demo2:1",query(),"評価!G8"),read(EX/"2_patch.json"))
        with self.assertRaises(ValueError):
            learn_header(self.m, "demo2:1",query(),"評価!D8")

    def test_contrast(self):
        data = read(EX/"contrast.json")
        self.assertEqual(len(contrast(**data)["hypotheses"]),4)
        for i,label in enumerate(("OK","NG")):
            data["samples"].append(dict(data["probes"][i],result=label))
        self.assertEqual(contrast(**data)["hypotheses"],["measured >= 200"])

    def test_real_format_import(self):
        with TemporaryDirectory() as td:
            p = Path(td) / "作業.sqlite3"
            with closing(sqlite3.connect(p)) as db, db:
                db.execute("CREATE TABLE reviews(id TEXT PRIMARY KEY, snapshot TEXT, state TEXT)")
                db.execute("INSERT INTO reviews VALUES(?,?,?)",("demo2",(EX/"2_review.json").read_text(encoding="utf8"),"pending"))
            before = p.read_bytes()
            with closing(Memory(":memory:")) as m:
                for _ in range(2):
                    self.assertEqual(m.import_db(p,"demo2")["ready"],["demo2:1"])
            self.assertEqual(before,p.read_bytes())

    def test_stdio(self):
        messages = [dict(jsonrpc="2.0",id=1,method="initialize"),
                    dict(jsonrpc="2.0",method="notifications/initialized"),
                    dict(jsonrpc="2.0",id=2,method="tools/list"),
                    dict(jsonrpc="2.0",id=3,method="tools/call",params={"name":"approve","arguments":{}})]
        raw = subprocess.check_output([sys.executable,str(EX.parent/"server.py"),"--db",":memory:","serve"],
                                      input="".join(json.dumps(r)+"\n" for r in messages),encoding="utf-8",timeout=10)
        res = [json.loads(l)["result"] for l in raw.splitlines()]
        self.assertEqual({t["name"] for t in res[1]["tools"]},
                         {"context", "check", "contrast", "suggest_header", "diagnose"})
        self.assertTrue(res[2]["isError"])

    def test_cannot_omit_previous_cases(self):
        n = self.m.propose(rule(3,215,"2026-06-01","B"))["draft"]
        report = self.m.evaluate(n,[test("x", query("213"),"NG","B")])
        self.assertTrue(report["omitted"])
        self.assertFalse(report["passed"])
        self.m.reject(n, "incomplete tests")
        with self.assertRaises(ValueError):
            self.m.approve(n,suite(True),"qa")

    def test_never_change_prior_scope(self):
        n = self.m.propose(rule(3,215,"2026-06-01","B"))["draft"]
        cases = suite(True)
        cases[-1]["expect"]["result"] = "NG"
        cases[0]["expect"]["margin_nm"] = "-1"
        report = self.m.evaluate(n,cases)
        self.assertTrue(all(t["correct"] for t in report["tests"]))
        self.assertFalse(report["passed"])
