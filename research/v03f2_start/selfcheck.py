from lab.reference import solve,read,run
from score import grade,unique
from copy import deepcopy
import unittest,json

class Test(unittest.TestCase):
    def setUp(self):
        self.r=run();self.s=read('scenarios.json');self.f=read('facts.json');self.m=read('model.json')
    def test_all(self):self.assertEqual(grade(self.r)['exact_scenarios'],[28,28])
    def test_trajectory(self):
        self.assertEqual([len(self.r[k]['remaining']) for k in ['S01','S02','S03','S04']],[6,3,2,1])
    def test_separation(self):
        self.assertEqual([self.r[k]['states']['fb'] for k in ['S01','S24','S25']],['boundary_pending','novel_candidate','out_of_scope'])
    def test_unknown_combination(self):
        self.assertEqual(self.r['S03']['states']['fc'],'boundary_pending')
    def test_retraction(self):self.assertEqual(self.r['S18'],self.r['S02'])
    def test_conflict(self):self.assertEqual(self.r['S14']['status'],'evidence_conflict')
    def test_gap(self):self.assertEqual(self.r['S13']['status'],'hypothesis_gap')
    def test_scope(self):self.assertEqual(self.r['S01'],self.r['S16'])
    def test_uncertainty(self):self.assertEqual(self.r['S01'],self.r['S15'])
    def test_duplicate(self):self.assertEqual(self.r['S21'],self.r['S09'])
    def test_mismatch(self):self.assertEqual(self.r['S22']['status'],'invalid_evidence')
    def test_no_invention(self):
        for k in ('fk','fl'):self.assertEqual(self.r['S04']['states'][k],'boundary_pending')
    def test_fact_conflict(self):self.assertEqual(self.r['S04']['states']['fo'],'source_conflict')
    def test_reorder(self):
        self.assertEqual(solve(self.m,self.f[::-1],self.s[3]),self.r['S04'])
        self.assertEqual(self.r['S26'],self.r['S04'])
    def test_span(self):
        f=deepcopy(self.f); f[0]['spans'][0][1]+=1
        with self.assertRaises(ValueError):solve(self.m,f,self.s[0])
    def test_duplicate_keys(self):
        with self.assertRaises(ValueError):json.loads('{"k":1,"k":2}',object_pairs_hook=unique)
    def test_coverage(self):
        self.r.pop('S01')
        with self.assertRaises(ValueError):grade(self.r)
    def test_graders(self):
        self.r['S01']['states']['fb']='known'
        self.assertEqual(grade(self.r)['state_cells'],[419,420])
if __name__=='__main__':unittest.main()
