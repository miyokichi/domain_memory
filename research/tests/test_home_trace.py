from pathlib import Path
import sys,unittest
if __name__=="__main__":
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import home_trace as t

class Trace(unittest.TestCase):
    def test_real_replay(self):
        records=t.archive()
        self.assertEqual([r["outcome"] for r in records],["unknown","OK"])
        self.assertEqual(records[0]["failure_reason"],"knowledge_gap")
        self.assertIsNone(records[1]["failure_reason"])
        for r in records:
            self.assertEqual(t.replay(r),r["outcome"])
        records[0]["output"]["numeric"]={"result":"OK"}
        with self.assertRaises(ValueError):
            t.replay(records[0])

    def test_classifications(self):
        self.assertEqual(t.classify(["unconfirmed"]),"knowledge_gap")
        self.assertEqual(t.classify(["representation_collision"]),"concept_gap")
        self.assertEqual(t.classify(["unconfirmed","tool_crash"]),"undetermined")
        self.assertEqual(t.classify([]),"undetermined")
        self.assertEqual(len(set(t.CATEGORIES.values())),9)
        self.assertEqual(t.classify(["invalid_json"]),"model_format")
        self.assertEqual(t.classify(["repeat"]),"inefficient")
        self.assertEqual(t.classify(["wrong_tool_args"]),"tool_contract")

    def test_regressions(self):
        self.assertEqual(t.regressions(),dict(fence="single_fence",repeated="duplicate",
                                            stale="hold",missing="hold",conflict="hold"))

if __name__=="__main__":
    unittest.main()
