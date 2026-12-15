import unittest
import json
from reformation import validate, vote, collect, consensus, revision, allowed, check_current
from expansion import digest

A=["has","A"]
SMALL=["size","le",1]
PROPOSAL=dict(when=A,rule="  a  ",falsifier="negative")
def event(*ps):
    return dict(finish="stop",body=json.dumps(dict(proposals=list(ps))))
def collect_test(*ps):
    return collect(event(*ps),"world/full","parent",["A"],"origin")


class ReformTests(unittest.TestCase):
    def test_syntax_entire_tree(self):
        for expr in [[],{},True,"exec",["size","eq",True],["size","eq",7],["size","ge",-1],
                     ["has","B"],["all",A],["any",*[A]*7],["not",A,A],["size","lt",1],
                     ["any",A,["bad"]]]:
            with self.assertRaises(ValueError):
                validate(expr,["A"])

    def test_depth_and_nodes(self):
        node=A
        for _ in range(5):
            node=["not",node]
        validate(node,["A"])
        with self.assertRaises(ValueError):
            validate(["not",node],["A"])
        group=["all",*[A]*5]
        validate(["all",*[group]*5],["A"])
        with self.assertRaises(ValueError):
            validate(["all",*[group]*5,A],["A"])

    def test_unknowns_count_and_unknown_input(self):
        self.assertEqual(vote(SMALL,["U","V"]),"exclude")
        self.assertEqual(vote(["not",A],["U","V"]),"include")
        self.assertEqual(vote(["all",A,SMALL],["A"]),"include")
        self.assertEqual(vote(["any",A,SMALL],["X","A"]),"include")
        self.assertEqual(consensus([A,SMALL],["A","U"]),"hold")
        self.assertEqual(consensus([],["A"]),"hold")
        for bad in [None,["A","A"],[""],"A"]:
            with self.assertRaises(ValueError):
                vote(A,bad)

    def test_partial_and_failure(self):
        bad=dict(PROPOSAL,when=["size","eq",False])
        p=collect_test(bad,PROPOSAL)
        self.assertEqual(p["valid"][0]["rule"],"  a  ")
        self.assertEqual(p["valid"][0]["index"],2)
        self.assertEqual(len(p["invalid"]),1)
        self.assertEqual(collect_test()["state"],"empty")
        self.assertEqual(collect_test(bad)["state"],"invalid_all")
        for body in ['{"proposals":[],"proposals":[]}',"[]","not-json"]:
            self.assertEqual(collect(dict(finish="stop",body=body),"k","p",["A"],"o")["state"],"syntax_error")
        self.assertEqual(collect(dict(error="timeout"),"k","p",["A"],"o")["state"],"generation_error")

    def test_gates(self):
        row=dict(status="hypothesis_gap",remaining=[],scope=dict(parent="v"))
        self.assertTrue(allowed(row,"v"))
        for status in ["invalid_evidence","withdrawn","evidence_conflict","candidate_only"]:
            self.assertFalse(allowed(dict(row,status=status),"v"))
        self.assertFalse(allowed(row,"other"))

    def test_revocation_recompute_and_scope(self):
        p=collect_test(PROPOSAL,dict(PROPOSAL,when=SMALL))
        a=dict(id="a",methods=["A"],answer="include")
        b=dict(id="b",methods=["U"],answer="exclude")
        old=revision(p,[a,b],["a"],"extended")
        self.assertEqual(len(old["remaining"]),1)
        self.assertFalse(old["can_decide"] or old["can_publish"])
        new=revision(p,[a,b],["a"],"extended",old["head"],"b")
        self.assertEqual(len(new["remaining"]),2)
        self.assertNotEqual(old["head"],new["head"])
        self.assertEqual(revision(p,[a,b],["a"],"extended",old["head"],"a")["status"],"invalidated")
        with self.assertRaises(ValueError):
            check_current(old,p,"world/minus","parent",old["head"])
        with self.assertRaises(ValueError):
            check_current(old,p,"world/full","parent",new["head"])
