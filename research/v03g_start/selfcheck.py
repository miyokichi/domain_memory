"""Offline controls. Not part of the production candidate engine."""
import unittest,sys,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'lab'))
from reference import read,run,pick,consensus,decide,main
from stress import stress
from score import grade,unique
class Cases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p=read('inputs/pool.json')
        cls.r=read('inputs/cases.json')['rule']
        cls.c=read('inputs/cases.json')['cases'][0]
        cls.grid=stress(cls.p)
    def test_offline(self):self.assertEqual(grade(main())['contract'],[45,45])
    def test_worst_case(self):self.assertEqual(self.grid['split/2']['false_single'],13)
    def test_falsification(self):
        self.assertEqual([self.grid[p+'/2']['gap_detected'] for p in ('split','challenge','reserve')],[0,4,8])
    def test_partial(self):
        self.assertEqual(self.grid['reserve/2']['missed_unresolved'],2)
    def test_three(self):self.assertEqual(self.grid['challenge/3']['gap_detected'],10)
    def test_four(self):self.assertEqual(self.grid['challenge/4']['gap_detected'],13)
    def test_no_false_gap(self):self.assertFalse(any(v['false_gap'] for v in self.grid.values()))
    def test_budget(self):
        for n,r in main().items():
            self.assertLessEqual(len(r['log']),int(n.split('/')[1]))
            self.assertEqual(len(r['log']),len({e['q'] for e in r['log']}))
    def test_zero(self):
        def forbidden(k):raise AssertionError(k)
        self.assertEqual(len(run(self.p,'reserve',0,forbidden)['remaining']),3)
    def test_empty(self):self.assertEqual(consensus(self.p,[],'a'),'hold')
    def test_no_bridge(self):self.assertEqual(decide(self.r,dict(self.c,bridge=None),'include'),['HOLD','no_bridge'])
    def test_threshold(self):self.assertEqual(decide(self.r,dict(self.c,value='0.200',unit='µm'),'include'),['OK','0'])
    def test_reject(self):self.assertEqual(decide(self.r,self.c,'exclude'),['HOLD','not_eligible'])
    def test_stale(self):self.assertEqual(decide(self.r,dict(self.c,current=False),'include')[0],'HOLD')
    def test_missing(self):
        x=main();x.pop('reserve/4/L7')
        with self.assertRaises(ValueError):grade(x)
    def test_duplicate(self):
        with self.assertRaises(ValueError):json.loads('{"a":1,"a":2}',object_pairs_hook=unique)
    def test_wrong_id(self):
        x=main();x['split/2/N9']['remaining']=[]
        self.assertEqual(grade(x)['contract'],[44,45])
    def test_false_numeric(self):
        r=grade(main())
        self.assertEqual(r['numeric']['split/2/N9']['false_numeric'],4)
        self.assertEqual(r['numeric']['reserve/2/N9']['false_numeric'],0)
        self.assertEqual(r['numeric']['reserve/2/M4']['missed_numeric'],7)
if __name__=='__main__':unittest.main()
