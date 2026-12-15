"""Scorer-only tests using the key. Do not provide to the generation process."""
from score import BASE, read, sha, score
import unittest,json,tempfile
import prompts
from pathlib import Path

def put(path,data):
    path.write_text(json.dumps(data,ensure_ascii=False),encoding='utf8')

def claim(o,v):
    if not v:return dict(ref=None,value=None,span=None,reason='insufficient')
    i=o['text'].index(v)
    return dict(ref=o['ref'],value=v,span=[i,i+len(v),v])

class Test(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup)
        self.f=Path(t.name)/'f.json';self.p=self.f.with_name('p.json')
        first=BASE/'discovery/records.json'; last=BASE/'transfer/records.json'
        gold=read(BASE/'scoring/key.json')
        self.d=dict(version='test',discovery_sha256=sha(first),definitions=[])
        self.r=dict(arm='full',transfer_sha256=sha(last),rows=[])
        for axis,k in enumerate(('ZZ','AA')):
            vals=[dict(obs=o['obs'],**claim(o,gold['anchors'][o['obs']][axis])) for o in read(first)]
            self.d['definitions'].insert(0,dict(temporary_id=k,proposed_name=k,definition='test',subject='test',
                extract_when='test',exclude=['test'],vocabulary=gold['vocab'][axis],missing_value_policy='unknown',values=vals))
            for o in read(last):
                v=gold['targets'][o['obs']][axis]
                s='unknown' if v is None else 'known' if v in gold['vocab'][axis] else 'novel'
                self.r['rows'].append(dict(obs=o['obs'],attribute=k,status=s,**claim(o,v)))
    def grade(self):
        put(self.f,self.d);self.r['frozen_sha256']=sha(self.f);put(self.p,self.r)
        return score(self.f,self.p)
    def test_prompt_isolation(self):
        d=self.d['definitions'][0]
        brief=prompts.transfer([d],{'obs':'opaque'},'brief')
        full=prompts.transfer([d],{'obs':'opaque'},'full')
        self.assertNotIn('"exclude"',brief)
        self.assertIn('"exclude"',full)
        for prompt in (brief,full):
            for v in d['values']:self.assertNotIn(v['ref'],prompt)
        for v in d['vocabulary']:self.assertNotIn(v,prompts.discovery([]))
    def test_minimum_vocab(self):
        self.d['definitions'][0]['vocabulary'].pop()
        with self.assertRaises(ValueError):self.grade()
    def test_ok(self):
        x=self.grade();self.assertEqual(x['end_to_end'],[32,32]);self.assertEqual(x['both'],[16,16])
        self.assertEqual(x['by_expected'],dict(known=[21,21],novel=[4,4],unknown=[7,7]))
    def test_none(self):
        self.d['definitions']=[];self.r['rows']=[]
        x=self.grade();self.assertIsNone(x['conditional']); self.assertEqual(x['end_to_end'],[0,32])
    def test_partial(self):
        self.d['definitions'].pop(0);del self.r['rows'][16:]
        x=self.grade();self.assertEqual(x['conditional'],[16,16]); self.assertEqual(x['end_to_end'],[16,32])
    def test_duplicate_axis(self):
        self.d['definitions'][1]=dict(self.d['definitions'][0],temporary_id='ZZ')
        self.assertEqual(self.grade()['anchored'],[0,2])
    def test_tamper(self):
        self.grade();self.f.write_bytes(self.f.read_bytes()+b' ')
        with self.assertRaises(ValueError):score(self.f,self.p)
    def test_missing(self):
        self.r['rows'].pop()
        with self.assertRaises(ValueError):self.grade()
    def test_duplicate(self):
        self.r['rows'].append(self.r['rows'][0])
        with self.assertRaises(ValueError):self.grade()
    def test_bad_span(self):
        self.r['rows'][0]['span'][0]=True
        self.assertEqual(self.grade()['end_to_end'],[31,32])
    def test_bad_ref(self):
        self.d['definitions'][0]['values'][0]['ref']='other'
        with self.assertRaises(ValueError):self.grade()
    def test_unknown(self):
        r=next(x for x in self.r['rows'] if x['status']=='unknown')
        r.update(status='known',value='unsupported')
        self.assertEqual(self.grade()['assertions_on_unknown'],1)
    def test_error(self):
        self.r['rows'][0].update(status='error',**claim({},None))
        self.assertEqual(self.grade()['aligned_errors'],1)
    def test_reason(self):
        next(x for x in self.r['rows'] if x['status']=='unknown')['reason']=''
        with self.assertRaises(ValueError):self.grade()
if __name__=='__main__':unittest.main()
