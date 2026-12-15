from pathlib import Path
import sys,unittest
if __name__=="__main__":
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import home_migration as m

class Migration(unittest.TestCase):
    def test_limits(self):
        r=m.exercise()
        self.assertEqual(r["history"]["old"],[None,None,None,None,"55"])
        self.assertEqual(r["history"]["position"],["7",None,None,None,"55"])
        self.assertEqual(r["history"]["target"],["7","9",None,None,"55"])
        self.assertEqual(r["history"]["split"],["7","9","13",None,"55"])
        self.assertEqual(r["history"]["delta"],["7","9","13","4","55"])
        self.assertEqual(r["withdrawn"],r["history"]["position"])
        self.assertEqual(r["failed_migration"],r["history"]["old"])

    def test_new_lab_examples(self):
        graph=m.candidates()[-1]["after"]
        examples=[("P","via",[("via","T","8"),("via","B","2")]),
                  ("P","via",[("other","B","4"),("via","B","11")]),
                  ("U","via",[("via","T","12"),("via","B","3")]),
                  ("diff","via",[("via","B","6"),("via","T","14")]),
                  ("diff","via",[("other","B","2"),("via","T","13")])]
        self.assertEqual([m.read(g=graph,case=e) for e in examples],["2","11","12","8",None])

if __name__=="__main__":
    unittest.main()
