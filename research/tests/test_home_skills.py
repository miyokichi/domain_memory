from pathlib import Path
import sys,unittest
if __name__=="__main__":
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import home_skills as lab

class Lab(unittest.TestCase):
    def test_full_coverage(self):
        branch=lab.propose(lab.incidents())
        self.assertEqual(len(branch["diff"]),6)
        self.assertEqual(lab.revoke(branch),lab.BASE)
        for example in lab.known():
            with self.subTest(case=example["id"]):
                before=lab.isolated(lab.BASE,example)
                after=lab.isolated(branch["after"],example)
                self.assertNotEqual(before,after)
                self.assertEqual(before["input_sha256"],after["input_sha256"])
        self.assertEqual(lab.BASE["unit"],False)

    def test_permission_and_rollback(self):
        branch=lab.propose(lab.incidents())
        for key in ["network","read","approval","exec","shell"]:
            with self.assertRaises(ValueError):
                lab.isolated(dict(branch["after"],**{key:True}),lab.known()[0])
        self.assertIsNone(lab.propose([{"failure_reason":"knowledge_gap"}]))
        self.assertIsNone(lab.propose([{"failure_reason":"undetermined"}]))
        branch["after"]["revision"]=False
        with self.assertRaises(ValueError):
            lab.revoke(branch)
if __name__=="__main__":
    unittest.main()
