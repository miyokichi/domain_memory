"""4A synthetic acceptance tests. No labels are used here."""
import unittest
from pathlib import Path
from copy import deepcopy
from phase4_io import read, digest, parse
from evidence_paths import root, advance, path_vote, current, confirm
from resume_case import run
from demo_recovery import data, project, baseline, replay

class Recovery(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source=data()
        cls.one=project(cls.source,"M4")
        cls.s=root(cls.one)
        cls.e,cls.w=cls.source["events"]
        cls.a=run(cls.one,cls.s)
        cls.t=advance(cls.s,cls.e,cls.s["head"])
        cls.b=run(cls.one,cls.t,cls.a)
        cls.u=advance(cls.t,cls.w,cls.t["head"])
        cls.c=run(cls.one,cls.u,cls.b)

    def test_A01_original(self):
        d=baseline()
        self.assertEqual((d["valid"],d["fit"],len(d["timeouts"])),(4,0,3))
        self.assertTrue(all(r["pair"][0]=="HOLD" for r in d["m4"].values()))

    def test_A02_direct(self):
        self.assertFalse(any(r["numeric"] for r in self.a["rows"].values()))
        for methods,want in [(["D","T"],"include"),(["T"],"exclude"),(["G"],"unknown"),([],"include")]:
            self.assertEqual(path_vote(self.s,methods)["entry"],want)
        with self.assertRaises(ValueError):path_vote(self.s,["T","T"])

    def test_A03_separate(self):
        p=run(self.one,self.s,analysis=True)
        labels=[r["analysis_prediction"] for r in p["rows"].values()]
        self.assertEqual([labels.count(k) for k in ("include","exclude","unknown")],[3,1,4])
        self.assertFalse(any(r["numeric"] for r in p["rows"].values()))
        self.assertEqual(self.b,run(self.one,self.t,self.a))

    def test_A04_recovery(self):
        for i,margin in [(1,"5"),(3,"0"),(8,"1")]:
            r=self.b["rows"][f"J{i:02}"]
            self.assertEqual(r["numeric"],["OK",margin])
            self.assertEqual(r["source"]["ref"],f"SIM!M{i}")
            self.assertEqual(r["rule"]["minimum_nm"],"200")
            self.assertEqual(len(r["paths"][0]["ids"]),2)
            self.assertIn("ev01",r["paths"][0]["ids"])

    def test_A05_impact(self):
        self.assertEqual(self.b["rows"]["J02"]["entry"],"exclude")
        self.assertEqual(self.b["rows"]["J02"]["reason"],"not_eligible")
        self.assertEqual(self.c["rows"]["J02"]["entry"],"unknown")
        self.assertEqual(len(self.c["impact"]["entry"]),4)
        self.assertEqual(len(self.c["impact"]["numeric"]),3)
        self.assertEqual(self.c["rows"],run(self.one,self.u)["rows"])

    def test_A06_direction_scope(self):
        self.assertEqual(path_vote(self.t,["B","D","G"])["entry"],"unknown")
        for k in ("purpose","revision","parent","subject"):
            with self.assertRaises(ValueError):current(self.t,dict(self.t["scope"],**{k:"other"}),self.t["head"])
        n=project(self.source,"N9")
        with self.assertRaises(ValueError):advance(root(n),self.e,root(n)["head"])
        empty=root(dict(self.one,confirmations=[]))
        other=confirm(empty,"z",["G"],"include")
        active=advance(other,dict(self.e,sequence=2),other["head"])
        self.assertEqual(path_vote(active,["E"])["entry"],"unknown")
        event=dict(self.e,sequence=2,event_id="chain",to="Z",**{"from":"G"})
        next_state=advance(self.t,event,self.t["head"])
        self.assertEqual(path_vote(next_state,["Z"])["entry"],"unknown")

    def test_A07_conflict_and_exclusion(self):
        self.assertEqual(path_vote(self.t,["G","B"],excluded=["G"])["entry"],"out_of_scope")
        s=confirm(self.t,"direct",["G","B"],"exclude")
        self.assertEqual(path_vote(s,["B","G"])["entry"],"evidence_conflict")

    def test_A08_alternative(self):
        s=confirm(self.t,"direct",["B","G"],"include")
        x=run(self.one,s,self.b)
        self.assertEqual(len(x["rows"]["J01"]["paths"]),2)
        v=advance(s,dict(self.w,sequence=3),s["head"])
        y=run(self.one,v,x)
        self.assertIn("J01",y["impact"]["support_only"])
        self.assertEqual(y["rows"]["J01"]["numeric"],["OK","5"])
        self.assertEqual(x["rows"]["J04"],y["rows"]["J04"])
        z=advance(v,dict(self.w,sequence=4,event_id="end",target="direct"),v["head"])
        self.assertIsNone(run(self.one,z,y)["rows"]["J01"]["numeric"])

    def test_A09_versions(self):
        self.assertEqual(advance(self.t,self.e,self.t["head"]),self.t)
        for s,e,h in [(self.s,self.e,"old"),(self.t,dict(self.e,to="X"),self.t["head"]),
                      (self.t,dict(self.w,target="missing"),self.t["head"]),
                      (self.t,dict(self.w,target="ev02"),self.t["head"])]:
            with self.assertRaises(ValueError):advance(s,e,h)
        bad=deepcopy(self.t);bad["events"][0]["to"]="X"
        for s,h in [(bad,self.t["head"]),(self.t,self.u["head"])]:
            with self.assertRaises(ValueError):current(s,s["scope"],h)
        with self.assertRaises(ValueError):run(self.one,self.t,self.a,commit_head=self.u["head"])
        with self.assertRaises(ValueError):parse('{"id":1,"id":1}')

    def test_A10_fail_closed(self):
        from evidence_paths import status
        self.assertEqual(len({status("unknown"),status("evidence_conflict"),status("unknown",gap=True),
                              status("unknown",failed=True)}),4)
        self.assertEqual(status("unknown",failed=True),"error")

    def test_A11_gates(self):
        for p in (self.a,self.b,self.c):
            self.assertTrue(all(p["rows"][f"J{i:02}"]["entry"]=="not_evaluated" for i in range(9,21)))
        d=baseline()
        self.assertEqual(d["s14"],"evidence_conflict")
        self.assertEqual(d["p_unknown"],["P01","P02","P03"])
        self.assertEqual(len([r for r in d["l7"].values() if r["pair"][0]!="HOLD"]),4)

    def test_A12_invariance(self):
        m=deepcopy(self.one)
        rename=lambda v:["v_"+x for x in reversed(v)]
        for c in m["cases"]:c["id"]="new"+c["id"]
        m["cases"].reverse()
        for r in m["confirmations"]:r["methods"]=rename(r["methods"])
        m["known_symbols"]=rename(m["known_symbols"])
        m["cards"]={k:rename(v) for k,v in m["cards"].items()}
        s=root(m)
        e=dict(self.e,to="v_G",cofactor_sets=[rename(x) for x in self.e["cofactor_sets"]],**{"from":"v_E"})
        z=run(m,advance(s,e,s["head"]))
        for k,v in self.b["rows"].items():
            self.assertEqual(z["rows"]["new"+k]["numeric"],v["numeric"])
        self.assertEqual(project(dict(self.source,events=[]),"M4"),self.one)
        changed=deepcopy(self.source)
        changed["events"][1]["quote"]="changed later"
        early=replay(self.source)
        late=replay(changed)
        for k in ("A1","A2","A3"):
            self.assertEqual(early["disclosure.json"][k],late["disclosure.json"][k])
            self.assertEqual(early["predictions.json"][k],late["predictions.json"][k])
        self.assertNotEqual(early["snapshots.json"]["A4"],late["snapshots.json"]["A4"])
