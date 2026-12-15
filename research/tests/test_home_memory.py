import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
if __name__=="__main__":
    sys.path.insert(0,str(ROOT))
import home_store as db


class Home(unittest.TestCase):
    def setUp(self):
        db.BASE.mkdir(parents=True,exist_ok=True)
        temp=tempfile.TemporaryDirectory(dir=db.BASE)
        self.addCleanup(temp.cleanup)
        self.profile=Path(temp.name).name

    def cmd(self,*args,ok=True):
        p=subprocess.run([sys.executable,"-I","-S","-B","-X","utf8","domain_memory_home.py",
                          "--profile",self.profile,"--json",*args],input=b"",cwd=ROOT,
                         capture_output=True,timeout=20)
        if not ok:
            self.assertNotEqual(p.returncode,0)
            return
        self.assertEqual(p.returncode,0,p.stderr)
        return json.loads(p.stdout)["data"]

    def simulate(self,*args):
        # Test fixture only. No unattended approval switch in the CLI.
        with db.session(self.profile) as conn:
            return db.change(conn,*args)

    def test_persistence_transfer_and_history(self):
        first=self.cmd()
        self.assertEqual(first["decision"]["hold_reason"],"unconfirmed")
        self.assertTrue(first["question"])
        self.assertEqual(self.cmd("source","A01")["source_revision"],"1")
        self.assertEqual(self.cmd("register","A02"),[])
        self.simulate("confirm","PBN1","B")
        self.assertEqual(self.cmd("ask","A01の根拠は？")["decision"]["selected_cell"],"測定結果!E4")
        b=self.cmd("ask","別ロットA02の合否を調べて")["decision"]
        self.assertEqual(b["numeric"],{"result":"NG","margin_nm":"-1"})
        self.assertEqual(b["selected_cell"],"測定結果!E3")
        self.assertEqual(first,self.cmd("restore","1"))
        self.assertEqual(len(self.cmd("knowledge")["events"]),1)

    def test_impact_correct_revoke(self):
        self.cmd()
        self.simulate("confirm","PBN1","B")
        self.simulate("revise","PBN1","202")
        changes=self.cmd("impact")
        self.assertEqual(set(changes),{"A01","A02"})
        self.assertEqual(changes["A01"]["after"]["numeric"]["result"],"NG")
        self.simulate("correct","E1","T")
        self.assertEqual(self.cmd("ask","A01")["decision"]["measurement_nm"],"218")
        self.simulate("revoke","E4")
        self.assertEqual(self.cmd("ask","A01")["decision"]["hold_reason"],"withdrawn")
        self.assertIsNotNone(self.cmd("ask","U01")["decision"]["numeric"])
        self.assertEqual(self.cmd("ask","A03")["decision"]["hold_reason"],"unconfirmed")
        with self.assertRaises(ValueError):
            self.simulate("revoke","E4")
        self.assertEqual(len(self.cmd("knowledge")["events"]),5)

    def test_unattended_refused(self):
        self.cmd()
        for args in [("confirm","PBN1","B"),("revise","PBN1","201"),("revoke","K01"),
                     ("correct","K01","T"),("ask","A01 A02"),("register","../other")]:
            self.cmd(*args,ok=False)
        self.assertFalse(self.cmd("knowledge")["events"])
        self.assertEqual(self.cmd("ask","V01")["decision"]["hold_reason"],"revision_mismatch")

    def test_tamper_and_conflict(self):
        self.cmd()
        self.simulate("confirm","PBN1","B")
        self.simulate("confirm","PBN1","T")
        self.assertEqual(self.cmd("ask","A01")["decision"]["hold_reason"],"evidence_conflict")
        self.simulate("revoke","E2")
        self.assertTrue(self.cmd("ask","A01")["decision"]["grounded"])
        with db.session(self.profile) as c:
            c.execute("update docs set data=? where id='A01'",(b"broken",))
        self.cmd("ask","A01",ok=False)

if __name__=="__main__":
    unittest.main()
