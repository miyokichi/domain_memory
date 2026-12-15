"""Offline package integrity and scorer self-test only. No production imports."""
import copy
import unittest
from score import ROOT, load, score
from baseline import predict


class Check(unittest.TestCase):
    def setUp(self):
        self.test_only = load(ROOT / 'scoring/expected.json')
        for row in self.test_only['rows']:
            if row['status'] == 'unknown':
                row['reason'] = 'selftest'

    def test_anchors(self):
        obs = {r['obs']:r for r in load(ROOT/'inputs/discovery.json')['items']}
        for p in load(ROOT/'fixtures/proposal_response.json')['proposals']:
            for example in p['values']:
                item = obs[example['obs']]
                self.assertEqual(example['ref'],item['ref'])
                a,b,t = example['span']
                i,j,v = item['differences'][p['temporary_id']]
                self.assertEqual(item['text'][i:j],v)
                self.assertEqual(item['text'][a:b],t)
                self.assertTrue(a <= i < j <= b)

    def test_references(self):
        items = {r['obs']:r for r in load(ROOT/'inputs/transfer.json')['items']}
        links = load(ROOT/'inputs/references.json')['links']
        self.assertEqual(len(items),18)
        self.assertEqual(len({r['document'] for r in links}),18)
        self.assertEqual({(k,r['ref']) for k,r in items.items()},
                         {(r['obs'],r['ref']) for r in links})
        for r in self.test_only['rows']:
            if r['span']:
                t = items[r['obs']]
                a,b,text = r['span']
                self.assertEqual((t['text'][a:b],t['ref'],text),(text,r['ref'],r['value']))

    def test_baseline(self):
        r=score(predict())
        self.assertEqual(r['fully_correct_attributes'],[26,36])
        self.assertEqual(r['fully_correct_observations'],[10,18])
        self.assertEqual((r['assertions_on_unknown'],r['missed_evidence']),(4,6))

    def test_scorer(self):
        self.assertEqual(score(self.test_only)['failures'],[])
        for field,bad in [('ref','wrong'),('value','wrong'),('span',[-1,1,'!']),('status','novel')]:
            p=copy.deepcopy(self.test_only)
            p['rows'][0][field]=bad
            self.assertEqual(len(score(p)['failures']),1)

    def test_invalid(self):
        for op in ('duplicate','missing','version'):
            p=copy.deepcopy(self.test_only)
            if op=='duplicate':
                p['rows'].append(p['rows'][0])
            elif op=='missing':
                p['rows'].pop()
            else:
                p['version']='wrong'
            with self.assertRaises(ValueError):
                score(p)


if __name__ == '__main__':
    unittest.main()
