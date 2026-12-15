from copy import deepcopy
from pathlib import Path
import sys,unittest
if __name__=="__main__":
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import home_structure as hs
import home_model as model
from home_store import initial,synthetic


class Proposals(unittest.TestCase):
    def test_operations(self):
        g=model.build(synthetic("A01"),initial())
        old=deepcopy(g)
        for op,args in [
            ("ADD_ATTRIBUTE",dict(key="attr:side",data={"values":["T","B"]},depends=["concept:CD"])),
            ("ADD_RELATION",dict(key="rel:target",data={"kind":"measured_for"},depends=["concept:CD","attr:position"])),
            ("SPLIT_CONCEPT",dict(key="concept:CD",parts=["concept:top","concept:base"])),
            ("MERGE_CONCEPT",dict(key="concept:CD",parts=["concept:top","concept:base"])),
            ("REFINE_SCOPE",dict(key="rule:K01",scope="PAN1")),
            ("REPLACE_RULE",dict(key="rule:K01",selector="T")),
            ("DEPRECATE",dict(key="rule:K01"))]:
            if op=="MERGE_CONCEPT":
                continue
            p=hs.propose(g,op,args,"test reason",["counterexample"])
            self.assertTrue(p["diff"]["changed"] or p["diff"]["added"])
            self.assertEqual(g,old)
            self.assertEqual(hs.revert(p),old)
            self.assertFalse(p["can_publish"] or p["approved"])
            if op=="SPLIT_CONCEPT":
                merge=hs.propose(p["after"],"MERGE_CONCEPT",args,"same meaning",["counter"])
                self.assertEqual(merge["after"],old)

    def test_no_unfounded_proposal(self):
        self.assertIsNone(hs.suggest("ok"))
        self.assertIsNone(hs.suggest("evidence_conflict"))
        self.assertEqual(hs.suggest("missing_attribute"),"ADD_ATTRIBUTE")
        self.assertEqual(hs.suggest("representation_collision"),"SPLIT_CONCEPT")
        self.assertEqual(hs.suggest("common_counterexample"),"ADD_RELATION")

if __name__=="__main__":
    unittest.main()
