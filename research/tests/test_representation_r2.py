"""Prefix-one checks. Only the first released confirmation is used."""
import unittest
from copy import deepcopy
from phase4_io import location,read,canonical,digest
from representation_r2 import load_jobs,compare,project,EVENT
from representation_prefix import predict
from audit_representation_r1 import verify_vote


class PrefixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.w=location("v04c","run01")
        cls.jobs=load_jobs(cls.w)
        cls.prior=read(cls.w/"before_c01.json")["items"]

    def test_single_purpose(self):
        self.assertEqual(len(self.jobs),9)
        records=read(EVENT)["records"]
        for key,j in self.jobs.items():
            self.assertNotIn("records",j)
            for r in records:
                self.assertEqual(r["id"].encode() in canonical(j),r["purpose"]==j["scope"]["purpose"])
            self.assertNotIn(b"teach-N9-01",canonical(j))
            self.assertNotIn(b"c02",canonical(j["question"]))

    def test_wrong_scope_and_extra(self):
        j=self.jobs["N0/G1"]
        for k in ("scope","purpose","id","answer"):
            with self.assertRaises(ValueError):
                predict(dict(j,record=dict(j["record"],**{k:""})))
        with self.assertRaises(ValueError):predict(dict(j,records=[]))

    def test_all_rejections_and_survivors(self):
        for key,j in self.jobs.items():
            state=predict(j)
            report=compare(j,state,self.prior[key])
            self.assertTrue(report["matched"])
            self.assertEqual(len(state["live"])+len(state["rejected"]),len(j["rules"]))
            self.assertFalse(set(state["live"])&set(state["rejected"]))
            self.assertEqual(len(state["evidence_refs"]),len(j["evidence_refs"])+1)

    def test_no_candidate_still_records_external_fact(self):
        state=predict(self.jobs["N1/G0"])
        self.assertEqual(state["status"],"hypothesis_gap")
        self.assertEqual(state["live"],[])
        self.assertEqual(state["cost_spent"],1)
        self.assertEqual(state["mode"],"exogenous_prefix")
        self.assertFalse(state["autonomous"])

    def test_shared_refutation(self):
        key="N1/W4"
        self.assertEqual(self.prior[key]["kind"],"shared")
        state=predict(self.jobs[key])
        self.assertEqual(len(state["rejected"]),13)
        self.assertEqual(state["live"],[])
        self.assertTrue(compare(self.jobs[key],state,self.prior[key])["shared_refuted"])

    def test_drift(self):
        j=self.jobs["M/G1"]
        state=predict(j)
        prior=self.prior["M/G1"]
        with self.assertRaises(ValueError):compare(j,dict(state,rejected=[]),prior)
        with self.assertRaises(ValueError):compare(j,state,self.prior["M/G0"])
        bad=deepcopy(state)
        bad["live"].pop()
        with self.assertRaises(ValueError):project(bad,"a"*64)

    def test_new_votes(self):
        for key,j in self.jobs.items():
            state=predict(j)
            nxt=project(state,"a"*64)
            self.assertNotIn("record",nxt)
            snap=predict(nxt)
            verify_vote(nxt,snap)
            self.assertEqual(snap["parent"]["snapshot_id"],state["snapshot_id"])
            self.assertEqual(snap["question"]["id"],"c02")
            self.assertEqual(sorted(snap["votes"]),state["live"])
