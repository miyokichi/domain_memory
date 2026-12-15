"""3F.1 has no network or model dependency."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from discovery_trial import transfer
from reason_replay import replay, reason_kind, predict, ROOT, ARMS, MODES, read
from report_reasons import analyze, ratio

SOURCE = dict(obs="q",ref="s",text="🎨青の紙、丸の札")
DEFS = [dict(temporary_id="a",proposed_name="色",vocabulary=["青"]),
        dict(temporary_id="b",proposed_name="形",vocabulary=["三角"])]


def rows():
    return [dict(obs="q",ref="s",attribute=k,value=v,status=s,reason="原文")
            for k,v,s in [("a","青","known"),("b","丸","novel")]]


def reply(batch):
    return dict(body=json.dumps(dict(rows=batch),ensure_ascii=False),finish="stop")


def run(batch, mode, **kw):
    return replay(SOURCE,DEFS,reply(batch),mode,**kw)


def states(batch,mode,**kw):
    return {r["attribute"]:r["status"] for r in run(batch,mode,**kw)["rows"]}


class ReasonPolicy(unittest.TestCase):
    def test_original_and_absent_vs_null(self):
        batch=rows()
        batch[0]["reason"]=None
        self.assertEqual(run(batch,"A")["rows"],transfer(SOURCE,DEFS,reply(batch))["rows"])
        self.assertEqual(states(batch,"A"),dict(a="error",b="error"))
        self.assertEqual(states(batch,"B"),dict(a="known",b="novel"))
        self.assertIsNone(run(batch,"B")["rows"][0]["reason"])
        del batch[0]["reason"]
        self.assertEqual(reason_kind(batch[0]),"absent")
        self.assertEqual(states(batch,"B"),dict(a="error",b="error"))
        for m in "CD":
            result=run(batch,m)
            self.assertEqual(result["rows"][0]["span"],[1,2,"青"])
            self.assertIsNone(result["rows"][0]["reason"])
            self.assertEqual(result["raw"]["a"]["reason_kind"],"absent")
            self.assertNotIn("reason",result["raw"]["a"]["row"])

    def test_invalid_reason_types_and_dependency(self):
        for bad in (True,0,1,[],{},"","   "):
            batch=rows()
            batch[1]["reason"]=bad
            for mode in "ABC":
                self.assertEqual(states(batch,mode),dict(a="error",b="error"))
            self.assertEqual(states(batch,"D"),dict(a="known",b="error"))
            self.assertEqual(states(batch,"D",dependencies=[("a","b")]),dict(a="error",b="error"))

    def test_unknown_always_needs_reason(self):
        batch=rows()
        batch[1].update(status="unknown",ref=None,value=None)
        self.assertEqual(states(batch,"D")["b"],"unknown")
        for kwargs in (dict(reason=None),dict(value="丸"),dict(ref="s"),dict(quote_start=0)):
            for mode in MODES:
                self.assertEqual(states([batch[0],dict(batch[1],**kwargs)],mode)["b"],"error")
        del batch[1]["reason"]
        self.assertEqual(states(batch,"D")["b"],"error")

    def test_local_errors_and_no_status_repair(self):
        for change in (dict(ref="bad"),dict(status="known"),dict(status="error"),
                       dict(quote_start=True),dict(value="赤"),dict(quote_start=0)):
            batch=rows()
            batch[1].update(change)
            self.assertEqual(states(batch,"C"),dict(a="error",b="error"))
            self.assertEqual(states(batch,"D"),dict(a="known",b="error"))

    def test_repeated_quote_and_exact_name_mapping(self):
        batch=rows()[::-1]
        batch[0]["attribute"]="形"
        batch[1]["attribute"]="色"
        src=dict(SOURCE,text="青、青、丸")
        self.assertEqual(replay(src,DEFS,reply(batch),"D")["rows"][1]["status"],"error")
        batch[1]["quote_start"]=2
        for m in MODES:
            self.assertEqual(replay(src,DEFS,reply(batch),m)["rows"][1]["span"],[2,3,"青"])

    def test_shared_failure(self):
        batch=rows()
        for bad in (batch[:1],batch*2,[batch[0],batch[0]],[batch[0],dict(batch[1],obs="other")],
                    [batch[0],dict(batch[1],attribute="形")]):
            self.assertEqual(states(bad,"D"),dict(a="error",b="error"))
        for raw in ('{"rows":[],"rows":[]}',"[]","{}","broken"):
            result=replay(SOURCE,DEFS,dict(body=raw,finish="stop"),"D")
            self.assertEqual([r["status"] for r in result["rows"]],["error","error"])

    def test_predicted_files_and_no_overwrite(self):
        with TemporaryDirectory(dir=ROOT) as tmp:
            folder=Path(tmp)/"run"
            predict(folder)
            for arm in ARMS:
                self.assertEqual(len(read(folder/f"A-{arm}.json")["rows"]),32)
            self.assertEqual(len(read(folder/"contracts.json")),32)
            with self.assertRaises(FileExistsError):
                predict(folder)

    def test_independent_scores_and_seal(self):
        self.assertIsNone(ratio(0,0))
        with TemporaryDirectory(dir=ROOT) as tmp:
            folder=Path(tmp)/"sealed"
            predict(folder)
            report=analyze(folder)
            self.assertEqual(report["contracts"]["matched"],32)
            for arm in ARMS:
                self.assertEqual(report["modes"]["A"][arm]["score"]["end_to_end"],[2,32])
                self.assertEqual(report["modes"]["C"][arm]["score"],report["modes"]["D"][arm]["score"])
                self.assertEqual(report["steps"]["CD"][arm]["changed"],[])
            self.assertEqual(len(report["novel"]),8)
            self.assertEqual(len(report["steps"]["BC"]["full"]["changed"]),2)
            with (folder/"D-brief.json").open("a") as f:
                f.write(" ")
            with self.assertRaises(ValueError):
                analyze(folder)
