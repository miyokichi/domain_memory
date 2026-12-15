import copy
import unittest
from replay_lab import ROOT, read, packet, verify

class TestHandoff(unittest.TestCase):
    def setUp(self):
        self.s = read(ROOT/'inputs/s2.json')
        self.p = packet(self.s)
        self.ctx = self.s['context']

    def test_new_support(self):
        more = packet(read(ROOT/'inputs/s2plus.json'))
        self.assertEqual(self.p['body']['candidate_id'],more['body']['candidate_id'])
        self.assertNotEqual(self.p['sha256'],more['sha256'])

    def test_archive_retained(self):
        current=read(ROOT/'inputs/s3.json')
        before=copy.deepcopy(self.p)
        self.assertEqual(verify(self.p,self.s,current,self.ctx),'withdrawn')
        self.assertEqual(before,self.p)
        self.assertEqual(packet(self.s),self.p)

    def test_missing_current(self):
        self.assertEqual(verify(self.p,self.s,None,self.ctx),'current_unavailable')

    def test_irrelevant_key_order(self):
        self.assertEqual(packet(dict(reversed(list(self.s.items())))),self.p)

    def test_separate_selection(self):
        self.assertEqual(verify(self.p,self.s,self.s,self.ctx,flags=['selection_policy_missing']),'shadow_only')
        self.assertEqual(verify(self.p,self.s,self.s,self.ctx,operation='select'),'forbidden_operation')

    def test_bad_reference(self):
        self.s['observations'][0]['reference']['measurement']='D999'
        self.assertEqual(verify(self.p,self.s,self.s,self.ctx),'invalid_packet')

    def test_replay_t16(self):
        count=[packet(read(ROOT/'inputs'/f's{i}.json'))['body']['remaining'] for i in range(4)]
        self.assertEqual(count,[4,2,1,0])

    def test_unknown_blocker(self):
        self.assertEqual(verify(self.p,self.s,self.s,self.ctx,flags=['new_blocker']),'blocked')

if __name__=='__main__':
    unittest.main()
