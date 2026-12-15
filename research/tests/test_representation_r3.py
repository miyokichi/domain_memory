"""R3 only. Sealed R2, one new purpose-specific disclosure, no transfer fixtures."""
import unittest
from copy import deepcopy
from phase4_io import canonical,location,read,digest
from representation_prefix import predict
from representation_trial import current
from representation_r2 import compare
from representation_r3 import jobs,stage,restore,check_reversal,projected_step,prior_inputs


class FitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.w=location("v04c","run01")
        cls.start,cls.last,cls.prior=prior_inputs(cls.w)
        cls.jobs=jobs(cls.w,cls.last,cls.prior)

    def test_single_confirmation(self):
        self.assertEqual(len(self.jobs),9)
        for key,j in self.jobs.items():
            self.assertEqual(j["record"]["purpose"],j["scope"]["purpose"])
            self.assertNotIn("records",j)
            self.assertNotIn("rows",j)
            self.assertEqual(j["question"]["id"],"c02")
            self.assertNotIn(self.last[key]["confirmation"]["record"]["id"].encode(),canonical(j))
            for other in self.jobs.values():
                if other["scope"]["purpose"]!=j["scope"]["purpose"]:
                    self.assertNotIn(other["record"]["id"].encode(),canonical(j))

    def test_committed_ids(self):
        for key,j in self.jobs.items():
            out=predict(j)
            self.assertTrue(compare(j,out,self.prior[key])["matched"])
            self.assertEqual(len(out["live"])+len(out["rejected"]),len(j["rules"]))
            with self.assertRaises(ValueError):compare(j,dict(out,live=["wrong"]),self.prior[key])

    def test_foreign_parent(self):
        k="M/G1"
        altered=deepcopy(self.prior)
        altered[k]=self.prior["N0/G1"]
        with self.assertRaises(ValueError):jobs(self.w,self.last,altered)

    def test_gap_and_shared(self):
        for k in ("N1/G0","N1/W4"):
            out=predict(self.jobs[k])
            self.assertEqual(out["status"],"hypothesis_gap")
            self.assertEqual(out["live"],[])
            self.assertEqual(out["confirmation"]["question"],"c02")
            self.assertFalse(out["autonomous"])

    def test_historical_only(self):
        key="N1/G1"
        j=self.jobs[key]
        x=predict(j)
        node=stage(key,"2",x["config"],x["scope"],x["rules"],x["evidence_refs"],x["snapshot_id"],2)
        self.assertEqual(restore(node,None,historical=True),node["vectors"])
        with self.assertRaises(ValueError):restore(node,"old")
        with self.assertRaises(ValueError):restore(dict(node,branch="R1"),node["snapshot_id"])
        self.assertEqual(restore(node,node["snapshot_id"]),node["vectors"])

    def test_reversal_identity(self):
        k="N0/G1"
        j=self.jobs[k]
        state=stage(k,"1",j["config"],j["scope"],j["rules"],j["evidence_refs"],"a"*64,1)
        alt=stage(k,"R1",j["config"],j["scope"],j["rules"],j["evidence_refs"],"b"*64,2)
        self.assertTrue(check_reversal(alt,state))
        self.assertNotEqual(alt["snapshot_id"],state["snapshot_id"])
        wrong=stage(k,"R1",j["config"],j["scope"],{},j["evidence_refs"],"b"*64,2)
        with self.assertRaises(ValueError):check_reversal(wrong,state)

    def test_no_reuse(self):
        j=self.jobs["N0/G1"]
        state=predict(j)
        with self.assertRaises(ValueError):
            predict(projected_step(j,state["rules"],state["evidence_refs"],state["snapshot_id"]))
