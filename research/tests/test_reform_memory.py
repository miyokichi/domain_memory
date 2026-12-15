import unittest
from reformation import collect
from reform_memory import next_stage, withdraw_tests, projection, control
from discovery_trial import encode


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        exprs=[["has","A"],["size","ge",1]]
        event=dict(body=encode(dict(proposals=[dict(rule="mock",when=x,falsifier="neg")
                                               for x in exprs])).decode(),finish="stop")
        self.batch=collect(event,"test/full","v",["A"],"src")
        self.a=dict(id="first",answer="include",methods=["A"])
        self.b=dict(id="extra",answer="exclude",methods=["other"])

    def test_first_failure_and_revival(self):
        stages={}
        next_stage(self.batch,stages,"fit",[self.a],["first"])
        next_stage(self.batch,stages,"verified",[],["first"])
        next_stage(self.batch,stages,"extended",[self.b],["first"])
        self.assertEqual(stages["extended"]["first_rejection"]["P02"]["evidence"],"extra")
        ret=withdraw_tests(self.batch,stages)
        self.assertEqual(ret["trigger"]["status"],"invalidated")
        self.assertEqual(ret["validation"]["remaining"],["P01","P02"])
        self.assertEqual(stages["extended"]["remaining"],["P01"])

    def test_conflicting_validation_stops(self):
        stages={}
        next_stage(self.batch,stages,"fit",[self.a],["first"])
        with self.assertRaises(ValueError):
            next_stage(self.batch,stages,"verified",[dict(self.a,id="new",answer="exclude")],["first"])

    def test_hold_not_unanimous(self):
        outputs=projection([["has","A"],["size","ge",1]],dict(c=["U"],d=[]))
        self.assertEqual(outputs,dict(c="hold",d="exclude"))

    def test_fixed_control(self):
        self.assertEqual(control()["valid"][0]["id"],"H02")

    def test_transfer_consent_and_partial_errors(self):
        from reform_transfer import apply_all
        key="test/full"
        fixed=dict(parent=dict(branches={"test":dict(head="v")}))
        cards=dict(legacy={"a":["A"]},fresh={"x":["X"]})
        cases=dict(rule=dict(id="test",minimum_nm="200",scope="lab",revision="1",bridge="BR1"),
                   cases=[dict(id="row",card="a",scope="lab",revision="1",kind="measured",
                               fact="complete",bridge="BR1",ref="cell",unit="nm",value="205",
                               current=True,unique=True)])
        stages={}
        for name,extra in [("fit",[self.a]),("verified",[]),("extended",[self.b])]:
            next_stage(self.batch,stages,name,extra,["first"])
        memory=dict(batches={key:self.batch,"test/minus":dict(state="syntax_error")},stages={key:stages})
        bundle,audit=apply_all(fixed,memory,cards,cases)
        self.assertEqual(bundle["test/minus"],dict(error="syntax_error"))
        self.assertEqual(bundle[key]["stages"]["fit"]["decisions"]["row"],["OK","5"])
        self.assertEqual(bundle[key]["stages"]["fit"]["fresh"]["x"],"hold")
        self.assertEqual(bundle[key]["stages"]["extended"]["fresh"]["x"],"exclude")
        self.assertFalse(audit[key]["fit"]["rows"]["row"]["can_decide"])
        with self.assertRaises(ValueError):
            stages["fit"]["remaining"]=[]
            apply_all(fixed,memory,cards,cases)

