import unittest,copy
from lab.reference import load,normalize,compare,run

class Replay(unittest.TestCase):
    def setUp(self):
        self.d=load('definitions.json')['definitions']
    def test_roundtrip(self):
        mode,obj=normalize(load('keys.json')[2]['raw'],self.d)
        self.assertEqual(mode,'exact_name')
        self.assertEqual(obj['X1'],{'token':1,'verbatim':'  断面内の測定位置  '})
    def test_duplicate(self):
        self.d[0]['proposed_name']=self.d[1]['proposed_name']
        with self.assertRaises(ValueError): normalize(load('keys.json')[1]['raw'],self.d)
    def test_collision(self):
        self.d[0]['proposed_name']='X2'
        with self.assertRaises(ValueError): normalize('{"X2":1,"記録値の統計量":2}',self.d)
    def test_nested(self):
        obj=normalize('{"X1":{"記録値の統計量":"原文"},"X2":"断面内の測定位置"}',self.d)[1]
        self.assertEqual(obj['X1'],{'記録値の統計量':'原文'})
    def test_unchanged(self):
        a=load('revisions.json')[3]
        before=copy.deepcopy(a)
        self.assertEqual(compare(a['before'],a['current']),'reextract')
        self.assertEqual(a,before)
    def test_duplicates(self):
        with self.assertRaises(ValueError): normalize('{"X1":1,"X1":1,"X2":1}',self.d)
    def test_negation(self):
        self.assertEqual(run()['V04'],'reextract')
    def test_changed_scope(self):
        self.assertEqual(run()['V10'],'blocked')
    def test_repeat(self):
        self.assertEqual(run(),run())

if __name__=='__main__': unittest.main()
