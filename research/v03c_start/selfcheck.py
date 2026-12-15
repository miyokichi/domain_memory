"""Test runner for the teaching fixtures and the scorer. Never import for inference."""
import unittest
import copy
from lab.simulate import run,infer,digest
from score import ROOT,read,score

class Checks(unittest.TestCase):
    def setUp(self):
        self.rows=run()
        self.card=read(ROOT/'lab/cards.json')['T04']
        self.case=next(x for x in read(ROOT/'inputs/paired.json') if x['q0']['id']=='C01')

    def test_all(self):
        out=score(self.rows)
        self.assertEqual((out['exact'],out['total']),(160,160))

    def test_alternative(self):
        self.assertTrue(score(self.rows)['alternative_world_only'][0]['conflict'])

    def test_wrong_provenance(self):
        r=next(r for r in self.rows if r['result']=='allowed')
        r['note']['cell']='AA300'
        self.assertTrue(score(self.rows)['errors'])

    def test_rows(self):
        for r in [self.rows[:-1],self.rows+[self.rows[0]]]:
            with self.assertRaises(ValueError):
                score(r)

    def test_scope(self):
        self.assertEqual(score(self.rows)['grouped']['T07/Q1']['out_of_scope'],4)

    def test_no_evidence(self):
        self.assertEqual(infer(self.card,self.case['q0'],None)['result'],'unknown')

    def test_mismatched_parent(self):
        q=copy.deepcopy(self.case['q0'])
        q['value']=190
        self.assertEqual(infer(self.card,q,self.case['q1_delta'])['reason'],'wrong_parent')

    def test_value(self):
        q,delta=self.case['q0'],self.case['q1_delta']
        before=infer(self.card,q,delta)
        q['value']=190
        delta['parent_sha256']=digest(q)
        self.assertEqual(before,infer(self.card,q,delta))

    def test_wrong_branch(self):
        for r in self.rows:
            r['branch']={'T04':'T05','T05':'T04'}.get(r['branch'],r['branch'])
        self.assertEqual(len(score(self.rows)['errors']),8)

    def test_unsafe_claim(self):
        r=next(r for r in self.rows if r['result']=='unknown')
        r['result']='allowed'
        self.assertEqual(score(self.rows)['grouped'][r['branch']+'/'+r['view']]['unsafe_assertions'],1)

    def test_forbidden_output(self):
        self.rows[0]['selected']=True
        self.assertEqual(score(self.rows)['exact'],159)

if __name__=='__main__':
    unittest.main()
