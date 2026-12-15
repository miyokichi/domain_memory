from pathlib import Path
from copy import deepcopy
import json,sys,unittest
if __name__=="__main__":
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import home_model as m
import home_store as db

class Model(unittest.TestCase):
    def test_roundtrip(self):
        state,_=db.plan(db.initial(),"confirm","PBN1","B")
        graph=m.build(db.synthetic("A01"),state)
        recovered=json.loads(json.dumps(graph))
        self.assertEqual({n["type"] for n in graph["nodes"].values()},m.TYPES)
        self.assertEqual(m.reproduce(recovered),db.inspect(db.observe(db.synthetic("A01")),state))
        path=m.dependencies(graph,graph["root"])
        self.assertTrue({"rule:E1","concept:CD","source:SYN-A01","limit:PBN1"}<=path)
        new,_=db.plan(state,"revise","PBN1","202")
        newer=m.build(db.synthetic("A01"),new)
        self.assertIn("limit:PBN1",m.diff(graph,newer)["changed"])
        self.assertEqual(m.reproduce(newer)["numeric"]["result"],"NG")
        self.assertEqual(m.reproduce(graph)["numeric"]["result"],"OK")

    def test_invalid(self):
        g=m.build(db.synthetic("A01"),db.initial())
        for mutation in [dict(depends=["missing"]),dict(depends=["concept:CD"]),dict(type="Bad")]:
            broken=deepcopy(g)
            broken["nodes"]["concept:CD"].update(mutation)
            with self.assertRaises(ValueError):
                m.validate(broken)
        g["nodes"]["obs:SYN-A01:Y"]["data"]["unit"]="kg"
        with self.assertRaises(ValueError):
            m.validate(g)

if __name__=="__main__":
    unittest.main()
