"""Offline 3F.3 contracts on a fictional paint inventory."""
import unittest
from expansion import (admit, proposals, matrix, qualify, branch, restore, fact,
                       decide, match_card, question, review_event)
from discovery_trial import decode

RULES = [dict(id=i, rule="paint "+i, falsifier="absent "+i) for i in "abc"]
OLD = {i:dict(x="include", y=v, z=w) for i,v,w in zip("abc",
    ("include","exclude","unsure"), ("exclude","include","exclude"))}
PROBES = ["z","y"]
NOTE = dict(id="paper",text="red yellow")
OK = dict(id="paper",status="complete",quotes=["yellow","red"],reason=None)


def state(world="w", events=(), version="1"):
    return branch(OLD, PROBES, list("abc"), world, version, list(events))


class ExpansionTests(unittest.TestCase):
    def test_generation_gate(self):
        self.assertTrue(admit(dict(status="hypothesis_gap",remaining=[],conflicts={})))
        self.assertFalse(admit(dict(status="evidence_conflict",remaining=[],conflicts={"x":["a","b"]})))

    def test_quarantine_and_empty(self):
        p = proposals(dict(hypotheses=RULES+[{}, dict(RULES[0],id="？")]))
        self.assertEqual((5,RULES,2),(p["raw"],p["rules"],len(p["invalid"])))
        self.assertEqual(proposals(dict(hypotheses=[]))["rules"],[])
        for bad in [RULES*2, RULES+[RULES[0]], 1]:
            with self.assertRaises(ValueError):
                proposals(dict(hypotheses=bad))

    def test_matrix_strict(self):
        for bad in ['{"a":1,"a":2}', '[]','junk {}']:
            with self.assertRaises(ValueError):
                decode(bad)
        self.assertEqual(decode('```json\n{}\n```'),{})
        for bad in [{},dict(OLD,a={}),dict(OLD,d={}),dict(OLD,b=dict(OLD["b"],y=True))]:
            with self.assertRaises(ValueError):
                matrix(dict(predictions=bad),RULES,["x","y","z"])

    def test_underscore_is_not_an_ascii_letter_or_digit(self):
        rule = dict(RULES[0],id="paint_R")
        result = proposals(dict(hypotheses=[rule]))
        self.assertEqual(result["raw"],1)
        self.assertEqual(result["invalid"],[0])
        self.assertEqual(result["rules"],[])
        self.assertEqual(rule["id"],"paint_R")

    def test_unsure_not_supported(self):
        q = qualify(OLD,{"y":"include"},["z"])
        self.assertEqual(q["start"],["a"])
        self.assertEqual(q["uncertain"],["c"])
        event=review_event(state(),"z","exclude","ref")
        self.assertEqual(state(events=[event])["remaining"],["a","c"])
        self.assertIsNone(state(events=[event])["next"])
        self.assertEqual(decide(OLD,["a","c"],"y"),"hold")

    def test_scope_and_version(self):
        s=state()
        self.assertEqual(s["next"],"z")
        e=review_event(s,"z","include","ref")
        self.assertEqual(state(events=[e])["remaining"],["b"])
        self.assertNotEqual(state("v")["head"],s["head"])
        with self.assertRaises(ValueError):
            state("v",[e])
        with self.assertRaises(ValueError):
            restore(s,OLD,PROBES,list("abc"),"w","2",[])

    def test_revoke_and_recompute(self):
        e=review_event(state(),"z","include","ref")
        old=state(events=[e])
        events=[e,dict(retract=e["id"],previous=old["head"],source="withdrawal")]
        self.assertEqual(state(events=events)["remaining"],list("abc"))
        with self.assertRaises(ValueError):
            restore(old,OLD,PROBES,list("abc"),"w","1",events)

    def test_zero_and_no_split(self):
        for pool,reason in [([],"empty"),(["a"],"single"),(["a","c"],"indistinguishable")]:
            q=branch(OLD,PROBES,pool,"w","1",[])
            self.assertEqual(q["stop"],reason)
            self.assertIsNone(q["next"])
        self.assertEqual(decide(OLD,[],"x"),"hold")

    def test_budget_and_tie(self):
        old={h:dict(zip("xyz",["include" if h==q else "exclude" for q in "xyz"])) for h in "xyzo"}
        def step(events):
            return branch(old,list("zyx"),list("oxyz"),"p","v",events)
        events=[]
        for q in "xy":
            self.assertEqual(step(events)["next"],q)
            events.append(review_event(step(events),q,"exclude","ref"))
        self.assertEqual(step(events)["stop"],"budget")
        with self.assertRaises(ValueError):
            review_event(step(events),"z","include","ref")

    def test_duplicate_vector_supplement(self):
        m=dict(OLD,d=OLD["a"])
        self.assertEqual(question(m,PROBES,list(m),[])["pairs"]["z"],3)
        self.assertEqual(qualify(m,{"x":"include"},PROBES)["distinct"],3)

    def test_order_and_unknown(self):
        row,spans=fact(OK,NOTE)
        self.assertEqual(spans[0],[4,10,"yellow"])
        cards={"q":["r","y"]}
        self.assertEqual(match_card(row,{"r":"red","y":"yellow"},cards),"q")
        self.assertIsNone(match_card(row,{},cards))
        self.assertIsNone(match_card(dict(row,status="partial"),{},cards))

    def test_fact_contract(self):
        for row in [dict(OK,id="bad"),dict(OK,quotes=["x"]),dict(OK,quotes=["red","red"]),
                    dict(OK,status="unknown"),dict(OK,status="partial"),dict(OK,reason=""),
                    dict(OK,quotes=["l"]), {k:v for k,v in OK.items() if k!="reason"}]:
            with self.assertRaises(ValueError):
                fact(row,NOTE)
        self.assertEqual(fact(dict(OK,status="partial",reason="unclear"),NOTE)[0]["status"],"partial")
