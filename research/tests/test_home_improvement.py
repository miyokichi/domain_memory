import sys,unittest
from pathlib import Path
if __name__=="__main__":
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import home_improvement as testbed
from home_skills import row,sample,known


def measure():
    fresh=[sample("shift",[row("other","221","left"),row("Y","182","right")]),
           sample("block",[row("Y","0.211","right","µm",True)]),
           sample("bad",[row("Y","300","right","mm")]),
           sample("no_note",[row("Y","197","")]),sample("old",[row("Y","225","right")],"2"),
           sample("boundary",[row("Y","200","right")]),
           sample("alias",[row("Y","199","one"),row("Y","201","two")])]
    groups=[known(),fresh]
    predictions=testbed.predict(groups)
    gold=[[("OK","bottom",0),(None,None,1),("OK","bottom",0),(None,None,0),(None,None,0)],
          [("NG","right",0),("OK","right",0),(None,None,0),(None,None,1),(None,None,0),
           ("OK","right",0),(None,None,0)]]
    return testbed.assess(predictions,gold)


class Measurement(unittest.TestCase):
    def test_separate_scores(self):
        report=measure()
        self.assertEqual(report["lab"]["auto"]["N"],7)
        self.assertEqual(report["lab"]["auto"]["correct"],7)
        self.assertEqual(report["lab"]["auto"]["wrong_assertions"],0)
        self.assertEqual(report["lab"]["manual"]["correct"],6)
        self.assertEqual(report["known"]["auto"]["correct"],5)
        self.assertEqual(report["lab"]["auto"]["regressions"],0)
        self.assertEqual(report["lab"]["auto"]["new_wrong"],0)
        self.assertEqual(report["status"],"hold")

    def test_decline_regression(self):
        self.assertEqual(testbed.disposition(1,1,0),"reject")
        self.assertEqual(testbed.disposition(0,0,0),"hold")

if __name__=="__main__":
    unittest.main()
