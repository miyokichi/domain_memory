import unittest
from phase4_io import digest
from demo_cases_4d import protocol, initial_material, development
from case_control_4d import WORKER


class Protocol(unittest.TestCase):
    def test_initial_stage_only(self):
        record,audits = initial_material()
        self.assertEqual(record["state"]["events"],[])
        self.assertEqual(record["state"]["stage"],"V0")
        self.assertEqual(record["next"]["snapshot_id"],digest(record["state"]))
        self.assertEqual(len(audits),2)
        self.assertEqual(audits[0]["result"],audits[1]["result"])

    def test_prediction_boundary(self):
        p = protocol()
        self.assertEqual(p["order"],["PBN*","PAR1","PAR2"])
        self.assertEqual(p["budgets"],[0,1,2,3])
        self.assertEqual(len(p["policies"]),5)
        self.assertEqual(set(WORKER)|{"phase4_io.py"},set(p["worker"]))
        self.assertFalse(p["can_decide"] or p["can_publish"])
        self.assertIn("selected_cell",p["output"])
        self.assertIn("support_sets",p["output"])
        self.assertNotIn("case_excel_4d.py",p["worker"])

    def test_known_walkthrough(self):
        artifacts = development()
        d = artifacts["development.json"]
        self.assertFalse(d["include_in_transfer"])
        self.assertEqual([row["numeric"] for row in d["walkthrough"][:2]],[None,None])
        self.assertEqual([r["numeric"]["margin_nm"] for r in d["walkthrough"][2:4]],["-9","15"])
        self.assertIsNone(d["walkthrough"][4]["numeric"])
        self.assertEqual(d["walkthrough"][5]["numeric"]["margin_nm"],"15")
        self.assertEqual([r["numeric"]["margin_nm"] for r in d["walkthrough"][6:]],["-7","3"])
        self.assertEqual(len(d["dev_history"]),6)
        self.assertEqual(len(d["cases"]),4)
        for case in d["cases"].values():
            self.assertEqual(set(case),set("HKUCD"))
