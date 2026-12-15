"""S0 dry tests use invented vectors, labels and case identifiers."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from hashlib import sha256

from phase4_io import ROOT,digest,store
from s0_metrics import summary,grades,anchor,check_anchors,conditions,metrics,changes
from s0_integrity import state,issue,validate_rows
from score_4c import launch
from s0_runner import render


def mock():
    ids=["toy-"+str(i) for i in range(6)]
    labels=dict(primary={p:dict.fromkeys(ids,v) for p,v in [("M4","exclude"),("N9","include")]},
                alternate_overrides={p:dict.fromkeys(ids[:3],v) for p,v in [("M4","include"),("N9","exclude")]})
    anchors={"D24":{},"D32":{}}
    expected={}
    trials={}
    for k in conditions():
        t,a,n=k.split("/")
        if n=="0":
            anchors["D24"].setdefault(a,{})[t]=expected["D24/"+k]=anchor(["0"*24],2)
            anchors["D32"].setdefault(a,{})[t]=[]
        anchors["D32"][a][t].append(anchor(["1"*32],2))
        expected["D32/"+k]=anchor(["1"*32],2)
        trials[k]={key:dict(status="ok",prediction=["hold","include","exclude"][int(n)]) for key in ids}
    return dict(trials=trials,expected=expected,prediction_hash="a"*64),labels,deepcopy(anchors)


class S0(unittest.TestCase):
    def test_counts(self):
        self.assertEqual(summary("CCWHHF"),dict(C=2,W=1,H=2,F=1,accuracy=2/6,coverage=3/6,
                                                  precision=2/3,completion=5/6))
        self.assertIsNone(summary("H"*6)["precision"])
        self.assertEqual(summary("F"*6)["F"],6)
        for k in ("precision","accuracy","completion","coverage"):
            self.assertIsNone(summary("F"*6)[k])
        self.assertIsNone(summary(None))
        with self.assertRaises(ValueError):summary("HHHHH")

    def test_failure_is_not_abstention(self):
        rows={"a":dict(status="error",prediction="hold"),"b":dict(status="ok",prediction="hold")}
        self.assertEqual(grades(rows,dict(a="include",b="include")),dict(a="F",b="H"))
        c=changes(dict(a="F",b="H",c="C"),dict(a="C",b="W",c="H"))
        self.assertEqual(c["failures"],{"a":"F->C"})
        self.assertEqual(c["counts"]["H->W"],1)
        self.assertEqual(c["counts"]["C->H"],1)

    def test_anchors_encoding(self):
        self.assertEqual(anchor(["10","01","10"],0),[2,1,sha256(b"01\n10\n").hexdigest()])
        self.assertEqual(anchor([],2),[0,0,sha256(b"").hexdigest()])
        job,_,a=mock()
        self.assertEqual(check_anchors(a,job["expected"]),36)
        a["D24"]["G0"]["N0"][2]="0"*64
        with self.assertRaises(ValueError):check_anchors(a,job["expected"])

    def test_counterfactuals(self):
        job,labels,_=mock()
        old=digest(job)
        out=metrics(job["trials"],labels,job["prediction_hash"])
        self.assertEqual(digest(job),old)
        a,b=out["primary"],out["alternate"]
        self.assertEqual(a["prediction_hash"],b["prediction_hash"])
        self.assertEqual(a["trials"]["N1/G0/1"]["C"],6)
        self.assertEqual(b["trials"]["N1/G0/1"]["C"],3)
        self.assertEqual(b["constants"]["M4"]["hold"]["H"],6)
        self.assertEqual(a["changes"]["N1/G0/0=>N1/G0/1"]["counts"]["H->C"],6)
        self.assertIn("N0/G1/0=>N1/G1/0",a["changes"])
        self.assertIn("M/G0/2=>M/G1/2",a["changes"])
        labels["alternate_overrides"]["N9"]["foreign"]="exclude"
        with self.assertRaises(ValueError):metrics(job["trials"],labels,job["prediction_hash"])

    def test_effective_evidence_and_input_rules(self):
        c={"known_symbols":["J"],"other_counts":[0,1]}
        with self.assertRaises(ValueError):state(c,["x","y"])
        with self.assertRaises(ValueError):state(c,["J","J"])
        with self.assertRaises(ValueError):state(c,["J"],False)
        sample=dict(methods=["x"],answer="include")
        opposite=dict(sample,answer="exclude")
        self.assertEqual(issue(c,[sample,opposite]),"evidence_conflict")
        self.assertEqual(issue(c,[sample,dict(opposite,methods=["y"])]),"representation_gap")
        self.assertEqual(issue(c,[],count=0),"hypothesis_gap")
        self.assertEqual(issue(c,[],complete=False),"search_incomplete")
        self.assertEqual(issue(c,[],failed=True),"error")

    def test_frozen_row_validation(self):
        ids=["toy-"+str(i) for i in range(6)]
        h={k:dict(vectors={},snapshot_id=digest(k)) for k in conditions()}
        rows=[dict(series=k,input_id=x,state_index=i+26,snapshot_id=h[k]["snapshot_id"],
                   prediction="hold",status="ok",basis="no_candidate",hold_reason="no_candidate",
                   groups=dict(include=[],exclude=[])) for k in h for i,x in enumerate(ids)]
        self.assertEqual(len(validate_rows(h,rows,set(range(26)),set())),27)
        for key,value in [("state_index",25),("input_id",ids[1]),("prediction","include"),("basis","disagreement")]:
            bad=deepcopy(rows)
            bad[0][key]=value
            with self.assertRaises(ValueError):validate_rows(h,bad,set(range(26)),set())

    def test_isolated_fake_files(self):
        job,labels,anchors=mock()
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            files=[Path(tmp)/k for k in ("labels.json","anchors.json")]
            pins=[store(p,x) for p,x in zip(files,[labels,anchors])]
            got=launch(job,files,pins,"mock")
            self.assertEqual(got["anchors_checked"],36)
            self.assertEqual(got,launch(job,files,pins,"mock"))
            for wrong in [["0"*64,pins[1]],[pins[0],"0"*64]]:
                with self.assertRaises(ValueError):launch(job,files,wrong,"mock")

    def test_missing_or_extra_anchor(self):
        job,_,anchors=mock()
        incomplete=deepcopy(anchors)
        incomplete["D32"]["W4"]["M"].pop()
        duplicate=dict(anchors,copy=anchors)
        for bad in (incomplete,duplicate,{}):
            with self.assertRaises(ValueError):check_anchors(bad,job["expected"])

    def test_mock_comparison(self):
        job,labels,_=mock()
        out=dict(metrics=metrics(job["trials"],labels,job["prediction_hash"]),
                 anchors=job["expected"],diagnostic={"mock":dict(total=1,include=0,exclude=1,minimum=4)},
                 legacy_counterfactual={"mock":dict(exact_possible=False)})
        report=render(out)
        self.assertEqual(report.count("|N1/G1/2|"),2)
        self.assertIn("算出不能",report)
        self.assertIn("H→W",report)
        self.assertIn("常時 hold",report)

    def test_reject_duplicate_json_key(self):
        job,labels,anchors=mock()
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            files=[Path(tmp)/k for k in ("labels.json","anchors.json")]
            files[0].write_bytes(b'{"primary":{},"primary":{}}')
            with self.assertRaisesRegex(ValueError,"duplicate JSON key"):
                launch(job,files,[sha256(files[0].read_bytes()).hexdigest(),store(files[1],anchors)],"mock")
