"""Only for checking the shipped scorer and synthetic fixtures."""
from lab.reference import run
from score import grade,unique
import unittest,json

class Check(unittest.TestCase):
    def setUp(self):self.p=run()
    def test_reference(self):
        self.assertEqual(grade(self.p),dict(matched=32,total=32,failed={}))
    def test_policy_null(self):
        self.assertEqual(self.p['K02']['A'],['error','error'])
        self.assertEqual(self.p['K02']['B'],['known','known'])
    def test_policy_absent(self):
        self.assertEqual(self.p['K03']['B'],['error','error'])
        self.assertEqual(self.p['K03']['C'],['known','known'])
    def test_individual(self):
        self.assertEqual(self.p['K07']['C'],['error','error'])
        self.assertEqual(self.p['K07']['D'],['error','known'])
    def test_family(self):
        for k in ['K18','K19','K20','K21','K22','K23','K31']:
            self.assertEqual(self.p[k]['D'],['error','error'])
    def test_coverage(self):
        self.p.pop('K01')
        with self.assertRaises(ValueError):grade(self.p)
    def test_missing_policy(self):
        self.p['K02'].pop('A')
        with self.assertRaises(ValueError):grade(self.p)
    def test_order(self):
        self.p['K06']['D'].reverse()
        self.assertEqual(grade(self.p)['failed'],{'K06':['D']})
    def test_duplicate(self):
        with self.assertRaises(ValueError):json.loads('{"a":0,"a":1}',object_pairs_hook=unique)
    def test_duplicate_word(self):
        self.assertEqual(self.p['K25']['D'],['error','known'])
        self.assertEqual(self.p['K26']['D'],['known','known'])
if __name__=='__main__':unittest.main()
