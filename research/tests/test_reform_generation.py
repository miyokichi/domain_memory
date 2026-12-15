import unittest
from reform_generation import setup, tasks, ORDER, build, ticket, restore_parent

class GenerationTests(unittest.TestCase):
    def test_input_and_order(self):
        cfg=setup()
        parent=restore_parent(cfg)
        jobs=tasks(parent)
        self.assertEqual(list(jobs),list(ORDER))
        self.assertEqual([len(x["records"]) for x in jobs.values()],[5,7,6,6])
        for w in ("M4","N9"):
            a=jobs[w+"/minus"]
            b=jobs[w+"/full"]
            self.assertEqual(a,dict(b,records=b["records"][:-1]))
            self.assertEqual(set(a["symbols"]),set("BTD"))
            self.assertEqual(len(a["old_rules"]),3)
            self.assertTrue(all(set(r)=={"methods","answer"} for r in b["records"]))
            for k in ("L7","M4","N9","H01","G補正","ゲイン補正","falsifier","source"):
                self.assertNotIn(k,build(**b).splitlines()[-1])
        self.assertEqual(parent["branches"]["L7"]["remaining"],["H02"])
        self.assertNotIn("L7/control",jobs)

    def test_limits(self):
        for i in (0,5):
            with self.assertRaises(ValueError):
                ticket(i,"M4/minus",{})
        with self.assertRaises(ValueError):
            ticket(1,"M4/full",{})
