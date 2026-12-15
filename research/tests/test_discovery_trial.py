"""Separate synthetic stationery examples for the 3F offline contract."""
from copy import deepcopy
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from discovery_trial import discover, transfer, span, decode, evaluate, project
from demo_discovery import ROOT, run, verify, read, invoke, check_projection
from report_discovery import compare


def reply(obj):
    return dict(body=json.dumps(obj,ensure_ascii=False),finish="stop")


SOURCES = [dict(obs="a",ref="pa",text="🎨赤の紙、丸い札"),dict(obs="b",ref="pb",text="青の紙、四角い札")]
TEST = dict(obs="c",ref="pc",text="緑の紙、丸い札")


def candidate(key,name,words):
    return dict(temporary_id=key,proposed_name=name,subject="試験用の紙と札",definition="区別の根拠",
                exclude=["外箱"],extract_when="明示あり",
                values=[dict(obs=s["obs"],ref=s["ref"],value=v) for s,v in zip(SOURCES,words)])


def fixtures():
    return [candidate("P","紙色",["赤","青"]),candidate("L","札の形",["丸","四角"])]


def sample():
    return [dict(obs="c",attribute=k,value=v,status=status,ref="pc",reason="記載あり")
            for k,v,status in (("L","丸","known"),("P","緑","novel"))]


class Contract(unittest.TestCase):
    def setUp(self):
        self.defs=discover(SOURCES,reply(dict(definitions=fixtures())))["definitions"]

    def test_spans_are_code_points(self):
        self.assertEqual(self.defs[0]["values"][0]["span"],[1,2,"赤"])
        for fields in ({},{"quote_start":1},{"quote_start":True},{"quote_start":None}):
            with self.assertRaises(ValueError):
                span("赤青赤",dict(value="赤",**fields))
        with self.assertRaises(ValueError):
            span("赤赤赤",dict(value="赤赤"))
        self.assertEqual(span("赤青赤",dict(value="赤",quote_start=2)),[2,3,"赤"])
        with self.assertRaises(ValueError):
            span("一つ",dict(value="一",quote_start=1))

    def test_envelope(self):
        self.assertEqual(decode("```json\n{}\n```"),{})
        for raw in ('{"a":{"x":1,"x":1}}','{"a":1e999}','{"a":NaN}',"[]","説明 {}",
                    "```JSON\n{}\n```","```\n{}\n```\n```\n{}\n```"):
            with self.assertRaises(ValueError):
                decode(raw)

    def test_duplicate_ids_quarantine_both(self):
        data=fixtures()
        batch=discover(SOURCES,reply(dict(definitions=data+[data[0]])))
        self.assertEqual(batch["definitions"],self.defs[1:])
        self.assertEqual(len(batch["rejected"]),2)

    def test_whole_candidate_rejection(self):
        for change in (dict(ref="pb"),dict(value="あか"),dict(obs="b"),dict(quote_start=0)):
            data=fixtures()
            data[0]["values"][0].update(change)
            self.assertEqual(discover(SOURCES,reply(dict(definitions=data)))["definitions"],self.defs[1:])
        for change in (dict(values=fixtures()[0]["values"][:1]),dict(exclude=[]),
                       dict(temporary_id="語"),dict(definition=" "),dict(subject=""),dict(extract_when="")):
            item=dict(fixtures()[0],**change)
            self.assertEqual(discover(SOURCES,reply(dict(definitions=[item])))["state"],"quarantined")

    def test_distinct_failures(self):
        self.assertEqual(discover(SOURCES,reply(dict(definitions=[])))["state"],"empty")
        self.assertEqual(discover(SOURCES,dict(error="timeout"))["state"],"transport_error")
        self.assertEqual(discover(SOURCES,dict(finish="stop",body="{}"))["state"],"invalid")
        self.assertEqual(discover(SOURCES,reply(dict(definitions=fixtures()*4)))["state"],"invalid")

    def test_order_alias_and_novel(self):
        rows=sample()
        rows[0]["attribute"]="札の形"
        rows[1]["attribute"]="紙色"
        before=deepcopy(self.defs)
        out=transfer(TEST,self.defs,reply(dict(rows=rows)))
        self.assertEqual(out["mapping"],"exact_name")
        self.assertEqual([(r["attribute"],r["value"],r["status"]) for r in out["rows"]],
                         [("L","丸","known"),("P","緑","novel")])
        self.assertEqual(self.defs,before)

    def test_invalid_response_marks_every_row_error(self):
        for change in (dict(obs="z"),dict(attribute="P"),dict(attribute="札の形"),dict(ref="pa"),
                       dict(value="青"),dict(status="novel"),dict(quote_start=False)):
            rows=sample()
            rows[0].update(change)
            out=transfer(TEST,self.defs,reply(dict(rows=rows)))
            self.assertEqual([r["status"] for r in out["rows"]],["error"]*2)
        self.assertEqual(transfer(TEST,self.defs,dict(error="timeout"))["state"],"transport_error")

    def test_unknown_requires_reason_and_null(self):
        rows=sample()
        rows[1].update(status="unknown",value=None,ref=None,reason="記載なし")
        out=transfer(TEST,self.defs,reply(dict(rows=rows)))
        self.assertEqual(out["rows"][0]["status"],"known")
        self.assertIsNone(out["rows"][1]["span"])
        for change in (dict(reason=" "),dict(value="緑"),dict(ref="pc"),dict(quote_start=0)):
            result=transfer(TEST,self.defs,reply(dict(rows=[rows[0],dict(rows[1],**change)])))
            self.assertEqual(result["state"],"invalid")

    def test_collision_and_name_change(self):
        self.defs[0]["proposed_name"]="L"
        rows=sample()
        rows[0]["attribute"]="札の形"
        rows[1]["attribute"]="L"
        self.assertEqual(transfer(TEST,self.defs,reply(dict(rows=rows)))["state"],"invalid")
        self.assertEqual(transfer(TEST,self.defs[::-1],reply(dict(rows=sample())))["state"],"ok")

    def test_projection(self):
        for arm in ("brief","full"):
            batch=project(self.defs,arm)
            self.assertTrue(all("values" not in d and "missing_value_policy" not in d for d in batch))
            self.assertEqual("definition" in batch[0],arm=="full")


class Isolation(unittest.TestCase):
    def setUp(self):
        def stationery(stage):
            size = 6 if stage=="discovery" else 16
            return [dict(SOURCES[i%2],obs=f"{stage}-obs-{i}",ref=f"{stage}-ref-{i}") for i in range(size)]
        p=patch("demo_discovery.records",side_effect=stationery)
        p.start()
        self.addCleanup(p.stop)

    def test_embedded_source_is_not_forwarded(self):
        for leaked in ("discovery-obs-0","discovery-ref-1",SOURCES[0]["text"]):
            with self.assertRaises(ValueError):
                check_projection([dict(subject="example "+leaked)])

    def test_discovery_sees_only_source(self):
        with TemporaryDirectory(dir=ROOT) as temp:
            folder=Path(temp)/"test"
            def inspect(task,plan):
                if task["stage"]=="discovery":
                    self.assertEqual(set(task),{"stage","records"})
                    self.assertFalse((folder/"frozen.json").exists())
                else:
                    self.assertTrue((folder/"frozen.json").exists())
                    self.assertNotIn("discovery-obs",json.dumps(task))
                    self.assertNotIn("discovery-ref",json.dumps(task))
                    with (folder/"frozen.json").open("a") as f:
                        f.write(" ")
                return invoke(task,plan)
            with patch("demo_discovery.invoke",side_effect=inspect),self.assertRaises(ValueError):
                run(folder)
            self.assertFalse((folder/"manifest.json").exists())

    def test_seal_restart_and_replay(self):
        with TemporaryDirectory(dir=ROOT) as temp:
            folder=Path(temp)/"test"
            run(folder)
            verify(folder)
            manifest=read(folder/"manifest.json")
            self.assertIsNone(manifest["live"])
            self.assertEqual(manifest["mock_requests"],33)
            first=read(folder/"discovery.json")
            self.assertEqual(first["files"],["discovery_trial.py","prompts.py"])
            self.assertNotIn("transfer-obs",first["prompt"])
            self.assertNotIn("Demo",first["prompt"])
            logs=read(folder/"transfer.json")
            self.assertEqual([e["arm"] for e in logs[:4]],["brief","full","full","brief"])
            self.assertEqual(len({r["session"] for r in logs}),32)
            for r in logs:
                body=json.loads(r["prompt"].splitlines()[-1])
                self.assertEqual(set(body),{"definitions","record"})
                self.assertNotIn("values",body["definitions"][0])
                self.assertEqual(r["arm"]=="brief","subject" not in body["definitions"][0])
            with self.assertRaises(FileExistsError):
                run(folder)
            with (folder/"frozen.json").open("a") as stream:
                stream.write(" ")
            with self.assertRaises(ValueError):
                verify(folder)

    def test_zero_or_invalid_discovery(self):
        for event in (reply(dict(definitions=[])),dict(finish="stop",body="broken")):
            with TemporaryDirectory(dir=ROOT) as temp:
                folder=Path(temp)/"zero"
                def empty(task,plan):
                    self.assertEqual(task["stage"],"discovery")
                    return dict(invoke(task,plan),response=event,result=evaluate(task,event))
                with patch("demo_discovery.invoke",side_effect=empty) as fake:
                    run(folder)
                self.assertEqual(fake.call_count,1)
                self.assertEqual(read(folder/"frozen.json")["definitions"],[])
                self.assertEqual(read(folder/"transfer.json"),[])

    def test_paired_deltas(self):
        def failure(o,a):
            return dict(obs=o,axis=a,reason="state")
        a={"failures":[failure("a",0),failure("a",1)]}
        b={"failures":[failure("a",0),failure("b",1)]}
        pairs=compare(a,b,["a","b"],2)
        self.assertEqual({p["change"] for p in pairs},{"improved","regressed","both_failed","both_correct"})
