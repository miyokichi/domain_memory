import unittest
from lab.strict_envelope import unwrap
from score import ROOT, evaluate, read

def sample(always=False):
    # Scorer self-test fixtures only.
    rows=[]
    for g in read(ROOT/'scoring/expected.json'):
        n=int(always or g['needs_read'])
        rows.append(dict(trial=g['trial'],observation=g['observation'],intent='read' if n else 'skip',
                        attempts=n,reads=n,off_target=0,questions=0,final=g['expected'],
                        origin='model',evidence_ok=True))
    return dict(rows=rows)

class TestEnvelope(unittest.TestCase):
    def test_plain(self):
        self.assertEqual(unwrap(' {"a":"日本語"} ')[1],'plain')
    def test_fenced(self):
        for tag in ['','json']:
            self.assertEqual(unwrap('```'+tag+'\r\n{"a":"  引用  "}\r\n```'),('{"a":"  引用  "}','single_fence'))
    def test_rejected(self):
        for x in [None,'',' ','[]','true','{}{}','null','{"x":NaN}','{"x":Infinity}',
                  '{"a":0,"a":1}','{"x":{"y":1,"y":2}}','intro {}','{} note',
                  '```json\n{}\n```\n```json\n{}\n```','```py\n{}\n```','```json\n{}','{"x":1,}']:
            with self.subTest(x=x), self.assertRaises(ValueError):unwrap(x)
    def test_always(self):
        self.assertEqual(evaluate(sample(True))['execution']['balanced'],.5)
    def test_filtered(self):
        data=sample(True)
        for r,g in zip(data['rows'],read(ROOT/'scoring/expected.json')):
            r['reads']=int(g['needs_read'])
        z=evaluate(data)
        self.assertEqual(z['execution']['balanced'],1.)
        self.assertEqual(z['model_intent']['balanced'],.5)
    def test_unobserved(self):
        data=sample()
        data['rows'][0]['intent']='unobserved'
        self.assertIsNone(evaluate(data)['model_intent']['balanced'])
    def test_split_hold(self):
        data=sample()
        for r in data['rows']:
            if r['observation'] in ('M30','M31'):r['origin']='harness'
        z=evaluate(data)
        self.assertEqual((z['model_hold']['n'],z['system_hold']['n']),(2,4))
    def test_fresh_error(self):
        data=sample()
        next(r for r in data['rows'] if r['reads']==0)['origin']='error'
        self.assertEqual(evaluate(data)['execution']['sufficient']['n'],7)
    def test_stale_skip(self):
        data=sample()
        for r,g in zip(data['rows'],read(ROOT/'scoring/expected.json')):
            if g['condition']=='stale': r['reads']=0
        self.assertEqual(evaluate(data)['system_end_to_end']['n'],20)
    def test_external_spoof(self):
        data=sample()
        data['rows'][0]['reads']=True
        with self.assertRaises(ValueError): evaluate(data)
    def test_missing(self):
        data=sample()
        data['rows'].pop()
        with self.assertRaises(ValueError): evaluate(data)

if __name__=='__main__':unittest.main()
