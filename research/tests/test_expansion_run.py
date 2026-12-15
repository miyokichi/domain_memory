"""Mock transport only. No experiment labels or live endpoint used."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from expansion_run import (ROOT, Trial, locked, prompt, run_trial, save, replay,
                           projected, parse_fact, reserve, invoke)


class RunTests(unittest.TestCase):
    def test_projection(self):
        rows=[dict(id="R",rule="green",falsifier="secret")]
        data=projected("paint",{"b":"blue"},rows,{"z":[]})
        self.assertNotIn("secret",prompt(data))
        self.assertEqual(set(data["rules"][0]),{"id","rule"})

    def test_ledger(self):
        with self.assertRaises(ValueError):
            reserve(22,"extract","abc")
        with TemporaryDirectory(dir=ROOT) as tmp:
            p=Path(tmp)/"x"
            h=save(p,{"test":1})
            with self.assertRaises(FileExistsError):
                save(p,{})
            with p.open("ab") as f:
                f.write(b" ")
            with self.assertRaises(ValueError):
                locked(p,h)

    def test_bad_fact_is_not_unknown(self):
        row,spans=parse_fact(dict(body="{}",finish="stop"),dict(id="x",text="foo"))
        self.assertEqual(row["status"],"error")
        self.assertEqual(spans,[])

    def test_answer_scope(self):
        table=json.dumps({"W":{"q":"exclude","private":"secret"}}).encode()
        self.assertEqual(invoke("review",{},table),["W"])
        self.assertEqual(invoke("review",dict(world="W",q="q"),table),"exclude")

    def test_separate_trial(self):
        with TemporaryDirectory(dir=ROOT) as tmp:
            p=Path(tmp)
            t=Trial(p,"mock")
            run_trial(t)
            self.assertEqual(t.count,4)
            bundle=t.get("bundle")
            self.assertEqual(bundle["plan"]["start"],["A","B"])
            self.assertEqual(t.get("outputs")["after"]["paint"]["paper"],"include")
            self.assertTrue(t.get("restored")["ok"])
            self.assertNotIn("falsifier",t.get("response-02")["prompt"])
            self.assertNotIn("paint",t.get("response-03")["prompt"])
            self.assertEqual(replay(t)["inferences"],0)
            self.assertEqual(set(t.get("response-04")["files"]),
                             {"expansion_worker.py","expansion.py","discovery_trial.py",
                              "prompts.py","live3f_wire.py"})

    def test_no_proposal_no_matrix(self):
        with TemporaryDirectory(dir=ROOT) as tmp:
            t=Trial(Path(tmp),"mock")
            t.fixture[0]={"hypotheses":[]}
            run_trial(t)
            self.assertEqual(t.count,2)
            self.assertEqual(t.get("bundle")["new"],{})
            self.assertEqual(t.get("bundle")["old"],{})
            self.assertEqual(t.get("outputs")["before"]["paper"],"hold")

    def test_matrix_error_isolated(self):
        with TemporaryDirectory(dir=ROOT) as tmp:
            t=Trial(Path(tmp),"mock")
            t.fixture[1]={}
            run_trial(t)
            self.assertIsNone(t.get("bundle")["old"])
            self.assertEqual(t.get("bundle")["facts"]["paper"]["status"],"complete")
            self.assertIsNone(t.get("outputs"))
