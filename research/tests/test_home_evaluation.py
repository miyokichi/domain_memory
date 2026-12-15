from pathlib import Path
import sys
import unittest
if __name__=="__main__":
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import home_evaluation as ev


class Comparison(unittest.TestCase):
    def test_equal_opportunity(self):
        matrix=ev.practice()
        self.assertEqual(len(matrix),36)
        for v in range(4):
            for cid in ("A01","A02","U01"):
                rows=[x for x in matrix if x["stage"]==v and x["case"]==cid]
                self.assertEqual(len(rows),3)
                self.assertEqual(len({x["source"] for x in rows}),1)
                self.assertEqual(len({x["prefix"] for x in rows}),1)
                self.assertEqual(len({x["budget"] for x in rows}),1)
                self.assertTrue(all(x["inferences"]==0 for x in rows))

    def test_fixed_external_expectations(self):
        predictions=ev.practice()
        # Hand-authored lab expectations; never passed to the trial.
        gold={"A01":[None,("201","OK","1"),("201","NG","-1"),None],
              "A02":[None,("199","NG","-1"),("199","NG","-3"),None],
              "U01":[("218","OK","18")]*4}
        result=ev.score(predictions,gold)
        self.assertEqual(result["E2"]["wrong"],0)
        self.assertEqual(result["E2"]["supported"],8)
        self.assertEqual(result["E2"]["appropriate_hold"],4)
        self.assertEqual(result["E0"]["excess_hold"],4)
        self.assertEqual(result["E1"]["unsupported_match"],4)
        with self.assertRaises(ValueError):
            ev.score(predictions[:-1],gold)
        predictions[0]["status"]="error"
        self.assertEqual(ev.score(predictions,gold)["E0"]["failed"],1)

if __name__=="__main__":
    unittest.main()
