"""Phase 4C I0/I1. Only public probes and historical confirmations."""
import unittest
from copy import deepcopy
from phase4_io import ROOT, read, digest, canonical
from rule_space import states, feature, search as legacy
from representation_space import config, synthesize, diagnostic, restrict, evaluate, status
from representation_trial import precommit, current, forecast
from demo_representation import public_inputs, initial, signatures


class Representation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.public=public_inputs()
        cls.protocol=cls.public["protocol"]
        cls.source=initial(cls.protocol)
        cls.rows=cls.source["N9"]["facts"]
        cls.cfg=config(cls.protocol,"G0","D24")

    def test_public_bytes(self):
        self.assertEqual(len(signatures()),3)
        self.assertEqual([q["id"] for q in self.public["questions"]["items"]],["c01","c02"])
        self.assertTrue(all(q["complete"] for q in self.public["questions"]["items"]))

    def test_confirmed_only(self):
        for purpose,job in self.source.items():
            self.assertEqual(len(job["facts"]),16)
            self.assertEqual(job["scope"]["purpose"],purpose)
            self.assertEqual(len({f["id"] for f in job["facts"]}),16)
            self.assertNotIn("groups",job)

    def test_domain_boundaries(self):
        c=config(self.protocol,"G1","D32")
        self.assertEqual(len(states(c)),32)
        self.assertEqual(len(states(self.cfg)),24)
        self.assertEqual(states(c)[-1],[1,1,1,3])
        for n in range(6):
            self.assertEqual(evaluate(c,[[["size_eq",n,False]]])[-1],"0")
        with self.assertRaisesRegex(ValueError,"out_of_domain"):feature(c,list("wxyz"))
        with self.assertRaises(ValueError):feature(self.cfg,["P","R","S"])

    def test_predicate_exact(self):
        c=config(self.protocol,"G1","D32")
        v=evaluate(c,[[["other_eq",1,False]]])
        self.assertEqual(v,"0100"*8)
        self.assertEqual(evaluate(c,[[["other_eq",1,True]]]),"1011"*8)
        for op,arg in (("has","V"),("other_eq",2),("other_eq",True),("size_eq",6)):
            with self.assertRaises(ValueError):evaluate(c,[[[op,arg,False]]])
        with self.assertRaises(ValueError):evaluate(self.cfg,[[["other_eq",1,False]]])

    def test_width_and_constant(self):
        term=[["has",x,True] for x in self.protocol["known"]]+[["size_eq",2,False]]
        with self.assertRaises(ValueError):evaluate(self.cfg,[term])
        self.assertEqual(evaluate(config(self.protocol,"W4","D24"),[term]).count("1"),1)
        for bad in ([],[[]],[[["has","B",True],["has","B",False]]]):
            with self.assertRaises(ValueError):evaluate(self.cfg,bad)

    def test_g0_replay(self):
        for job in self.source.values():
            rows=job["facts"]
            result=synthesize(self.cfg,rows[::-1])
            ref=legacy(self.cfg,rows)
            self.assertEqual(result["rules"],ref["rules"])
            self.assertEqual(result["combinations"],ref["combinations"])
            for v,r in result["rules"].items():self.assertEqual(evaluate(self.cfg,r),v)

    def test_cover_separate_from_rule(self):
        d=diagnostic(self.cfg,self.rows,self.public["diagnostic"])
        self.assertEqual(d["minimum"],4)
        self.assertEqual(d["include"],0)
        self.assertEqual(d["total"],1)
        self.assertEqual(len(d["leave_one_out"]),sum(r["answer"]=="exclude" for r in self.rows))
        self.assertEqual(len(d["witness"]),4)

    def test_regeneration(self):
        for arm in self.protocol["arms"]:
            c=config(self.protocol,arm,"D32")
            small=config(self.protocol,arm,"D24")
            large=synthesize(c,self.rows)
            original=synthesize(small,self.rows)
            self.assertEqual(restrict(c,small,large["rules"]),set(original["rules"]))
            for v,r in large["rules"].items():self.assertEqual(evaluate(c,r),v)

    def test_stop_states(self):
        self.assertEqual([status(n) for n in range(3)],["hypothesis_gap","candidate_only","investigating"])
        self.assertEqual(synthesize(dict(self.cfg,max_term_combinations=1),self.rows)["status"],"search_incomplete")
        r=next(row for row in self.rows if row["methods"]==["E"])
        for methods,expected in [(["E"],"evidence_conflict"),(["V"],"representation_gap")]:
            other=dict(r,id="control",methods=methods,answer="include")
            self.assertEqual(synthesize(self.cfg,[r,other])["status"],expected)

    def test_precommit_no_reply(self):
        c=config(self.protocol,"G0","D32")
        question=self.public["questions"]["items"][0]
        scope=self.source["N9"]["scope"]
        rules=synthesize(c,self.rows)["rules"]
        t=precommit(c,scope,"N0",self.rows,rules,question,None)
        self.assertEqual(t["include"]+t["exclude"],len(rules))
        self.assertEqual(t["power"],t["include"]*t["exclude"])
        for key,other in (("include","exclude"),("exclude","include")):
            self.assertEqual(len(t["if_answer"][key]["reject"]),t[other])
        self.assertEqual(t["snapshot_id"],current(t,t["snapshot_id"]))
        with self.assertRaises(ValueError):current(t,"stale")
        with self.assertRaises(ValueError):current(dict(t,power=-1),t["snapshot_id"])
        with self.assertRaises(ValueError):precommit(c,scope,"N0",self.rows,rules,dict(question,answer=None),None)
        empty=precommit(c,scope,"N0",self.rows,{},question,None)
        self.assertEqual(empty["kind"],"unidentifiable")

    def test_abstain(self):
        self.assertEqual(forecast([],0)["basis"],"no_candidate")
        self.assertEqual(forecast(["0","1"],0)["basis"],"disagreement")
        self.assertEqual(forecast(["0","0"],0)["answer"],"exclude")
