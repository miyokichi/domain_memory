"""R1 uses only the archived I1 public probes and the released teaching event."""
import unittest
from copy import deepcopy
from phase4_io import ROOT, read, location, digest, canonical
from demo_representation import public_inputs
from representation_r1 import seed_input, probe_input, R1_EVENT
from representation_seed import predict as seed
from representation_probe import predict as vote
from audit_representation_r1 import verify_vote


class Release(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.w=location("v04c","run01")
        cls.public=public_inputs()
        cls.m=read(cls.w/"manifest.json")
        cls.initial=read(cls.w/"public_checks.json")["checks"]
        cls.event=read(R1_EVENT)

    def job(self,key):
        return seed_input(self.public,self.m,key,self.event if key.startswith("N1/") else None)

    def test_controls_unchanged(self):
        for key,base in self.initial.items():
            self.assertEqual(self.job(key),base["exposed"])
            with self.assertRaises(ValueError):seed_input(self.public,self.m,key,self.event)

    def test_scope_and_source(self):
        for field in ("case_id","scope","purpose","applies_to_track","source","kind","answer","synthetic"):
            with self.assertRaises(ValueError):
                seed_input(self.public,self.m,"N1/G1",dict(self.event,**{field:"mismatch"}))
        with self.assertRaises(ValueError):seed_input(self.public,self.m,"N1/G1",None)

    def test_only_one_new_fact(self):
        for arm in self.public["protocol"]["arms"]:
            old=self.job("N0/"+arm)
            new=self.job("N1/"+arm)
            self.assertEqual(new["rows"][:-1],old["rows"])
            self.assertEqual(len(new["rows"]),17)
            self.assertEqual(new["rows"][-1]["methods"],self.public["diagnostic"]["methods"])
            self.assertEqual(new["large"],old["large"])

    def test_precommit_without_event(self):
        for arm in self.public["protocol"]["arms"]:
            job=self.job("N1/"+arm)
            result=seed(job)
            data=probe_input(job,result,self.public,"a"*64)
            self.assertNotIn(self.event["id"].encode(),canonical(data))
            self.assertNotIn("rows",data)
            self.assertNotIn("probe",data)
            snapshot=vote(data)
            self.assertEqual(snapshot["question"]["id"],"c01")
            self.assertEqual(snapshot["include"]+snapshot["exclude"],len(result["large"]["rules"]))
            verify_vote(data,snapshot)
            with self.assertRaises(ValueError):verify_vote(data,dict(snapshot,power=-1))

    def test_gap_keeps_question(self):
        job=self.job("N1/G0")
        result=seed(job)
        self.assertEqual(result["large"]["status"],"hypothesis_gap")
        snapshot=vote(probe_input(job,result,self.public,"b"*64))
        self.assertEqual((snapshot["kind"],snapshot["power"]),("unidentifiable",0))
        self.assertEqual(snapshot["votes"],{})

    def test_reject_drift(self):
        job=self.job("N1/W4")
        data=probe_input(job,seed(job),self.public,"a"*64)
        for field in ("rules","evidence_refs","scope"):
            altered=deepcopy(data)
            altered[field]={}
            with self.assertRaises(ValueError):vote(altered)
        with self.assertRaises(ValueError):vote(dict(data,answer=None))
