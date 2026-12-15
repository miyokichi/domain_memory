"""Phase 3G offline invariants."""
import unittest
from verification import select, trace, snapshot, evidence, measure, scope_for

POOL = dict(probes={"a":["x"],"b":["x","y"],"c":["y"]},votes={
    "X":dict(a="include",b="include",c="exclude"),
    "Y":dict(a="exclude",b="include",c="exclude"),
    "Z":dict(a="exclude",b="include",c="include")},
    transfer={"X":{"v":"include"},"Y":{"v":"exclude"},"Z":{"v":"include"}})
RULE = dict(id="rule",scope="test",revision="r",bridge="BR1",minimum_nm="200")
CASE = dict(id="row",card="v",kind="measured",value="0.200",unit="µm",ref="s!A1",
            scope="test",revision="r",fact="complete",bridge="BR1",current=True,unique=True)
SCOPE = scope_for(POOL,"x",RULE,"parent","challenge/3/x")


def run(policy="challenge",budget=3,answers=None):
    seq=answers or dict(a="include",b="include",c="exclude")
    return trace(POOL,policy,budget,SCOPE,seq.__getitem__)


class VerifyTests(unittest.TestCase):
    def test_split_single_is_unverified(self):
        row=run("split")
        self.assertEqual(row["status"],"candidate_only")
        self.assertEqual(row["unchecked"],["b","c"])
        self.assertFalse(row["can_publish"] or row["can_decide"])

    def test_challenge_and_shared(self):
        row=run()
        self.assertEqual([v["kind"] for v in row["log"]],["split","challenge","shared"])
        self.assertEqual(row["remaining"],["X"])

    def test_reservation_replans(self):
        answers=dict(a="exclude",b="exclude",c="exclude")
        short=run("reserve",2,answers)
        long=run("reserve",3,answers)
        self.assertEqual(short["log"][1]["q"],"b")
        self.assertEqual(long["log"][1]["q"],"c")
        self.assertEqual(short["status"],"hypothesis_gap")
        self.assertEqual(short["transfer"]["v"],"hold")
        self.assertEqual(len(run(budget=0)["log"]),0)

    def test_tie_priority_not_input_order(self):
        pool=dict(POOL,probes=dict(reversed(list(POOL["probes"].items()))))
        self.assertEqual(select(pool,list(pool["votes"]),[],"split",2)[0],"a")
        self.assertEqual(select(pool,list(pool["votes"]),[],"split",2,"cba")[0],"c")

    def test_unsure_is_not_consensus(self):
        pool=dict(POOL,votes={"X":dict(a="unsure",b="unsure",c="unsure")})
        self.assertIsNone(select(pool,["X"],[],"challenge",4))
        s=snapshot(pool,SCOPE,[evidence(SCOPE,"a","include")])
        self.assertEqual(s["remaining"],["X"])

    def test_unknown_and_conditional_do_not_repeat(self):
        for a,reason in [("unknown","stop_repeat"),("conditional","investigate_condition")]:
            s=run(answers={"a":a})
            self.assertEqual(s["status"],reason)
            self.assertEqual(len(s["log"]),1)
            self.assertEqual(s["transfer"]["v"],"hold")

    def test_conflict_invalid_scope_withdrawal(self):
        yes=evidence(SCOPE,"a","include")
        no=evidence(SCOPE,"a","exclude")
        self.assertEqual(snapshot(POOL,SCOPE,[yes,no])["status"],"evidence_conflict")
        for bad in [dict(yes,ref=""),dict(yes,answer="exclude"),dict(yes,scope=dict(SCOPE,purpose="y"))]:
            self.assertEqual(snapshot(POOL,SCOPE,[bad])["status"],"invalid_evidence")
        retract=dict(kind="retract",target=yes["id"],id="remove",scope=SCOPE)
        self.assertEqual(snapshot(POOL,SCOPE,[yes,retract])["status"],"withdrawn")

    def test_decimal_and_negative(self):
        self.assertEqual(self.pair(),["OK","0"])
        self.assertEqual(self.pair(value="0.199"),["NG","-1"])
        self.assertEqual(self.pair(value="210.00",unit="nm"),["OK","10"])
        self.assertEqual(self.pair(value="199.99999999999999999999999999999",unit="nm"),
                         ["NG","-0.00000000000000000000000000001"])
        for v in ["NaN","Inf","-1",False,None,"bad",float("nan"),float("inf")]:
            self.assertEqual(self.pair(value=v),["HOLD","value"])

    def test_replaced_or_withdrawn_head(self):
        prior=run()
        for head in [None,run(budget=0)["head"]]:
            self.assertEqual(measure(CASE,RULE,prior,SCOPE,current_head=head)["pair"],["HOLD","stale"])

    def test_unresolved_permutations(self):
        self.assertEqual(run()["log"][0]["q"],"a")
        self.assertEqual(select(POOL,[],[],"split",2),None)
        with self.assertRaises(ValueError):
            select(POOL,["X"],[],"split",5)

    def pair(self,**updates):
        s=run()
        return measure(dict(CASE,**updates),RULE,s,SCOPE,current_head=s["head"])["pair"]

    def test_order_of_checks(self):
        for changes,why in [({"bridge":None,"revision":"bad"},"no_bridge"),
                            ({"revision":"bad","current":False},"scope"),
                            ({"current":False},"stale"),({"fact":"partial"},"partial"),
                            ({"kind":"design"},"source"),({"ref":" "},"source"),
                            ({"unique":False},"selection_missing"),({"unit":"m"},"unit")]:
            self.assertEqual(self.pair(**changes),["HOLD",why])

    def test_not_eligible_is_not_dimension_failure(self):
        s=run(answers=dict(a="exclude",c="exclude",b="include"))
        self.assertEqual(measure(CASE,RULE,s,SCOPE,current_head=s["head"])["pair"],["HOLD","not_eligible"])
        s=run(budget=0)
        self.assertEqual(measure(CASE,RULE,s,SCOPE,current_head=s["head"])["pair"],["HOLD","unresolved"])

    def test_scope_and_integrity(self):
        s=run()
        for k in ("parent","purpose","branch"):
            self.assertEqual(measure(CASE,RULE,s,dict(SCOPE,**{k:"bad"}),current_head=s["head"])["pair"][0],"HOLD")
        self.assertEqual(measure(CASE,dict(RULE,minimum_nm="201"),s,SCOPE,current_head=s["head"])["pair"][0],"HOLD")
        s["events"][0]["answer"]="exclude"
        self.assertEqual(measure(CASE,RULE,s,SCOPE,current_head=s["head"])["pair"][0],"HOLD")
