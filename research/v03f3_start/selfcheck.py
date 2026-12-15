"""Positive/negative controls using scoring data. Do not use to create live predictions."""
from lab.engine import BASE,read,plan,select,apply,abstain,unique
from score import assess
from prompts import generate,predict
import json,unittest,sys

def control():
    seed=read(BASE/'inputs/seed.json')
    probes=read(BASE/'inputs/probes.json')['cards']
    worlds=read(BASE/'review/answers.json')
    g=read(BASE/'scoring/key.json')
    old={w:{**{r['id']:r['answer'] for r in seed['records']},**ans} for w,ans in worlds.items()}
    later={w:{k:'include' if k in g['include'][w] else 'exclude' for k in 'abcdefgh'} for w in worlds}
    facts={i:dict(id=i,status=r['status'],quotes=r['quotes'],reason='test') for i,r in g['rows'].items()}
    return dict(old=old,new=later,facts=facts,plan=plan(old,seed,probes,worlds))

class Test(unittest.TestCase):
    def setUp(self):self.b=control()
    def test_ideal(self):
        r=assess(self.b)
        self.assertEqual(r['facts'],[18,18])
        for w,z in r['results'].items():
            self.assertEqual(z['remaining'],[w])
            self.assertEqual(z['after']['exact'],[18,18])
            self.assertEqual(z['card_only'],[8,8])
    def test_predictions(self):
        a=assess(self.b)['results']
        self.assertEqual(a['L7']['after']['outputs']['w8'],'exclude')
        self.assertEqual(a['M4']['after']['outputs']['w8'],'include')
    def test_break_tie(self):
        self.assertEqual(self.b['plan']['branches']['M4']['log'][0]['q'],'p1')
    def test_unsure(self):
        self.assertEqual(apply(['u','v'],{'u':{'q':'unsure'},'v':{'q':'exclude'}},'q','include'),['u'])
        self.assertEqual(abstain(['include','unsure']),'hold')
    def test_no_pool(self):self.assertEqual(abstain([]),'hold')
    def test_no_gain(self):self.assertIsNone(select(['x'],{'x':{'q':'include'}},['q'],set()))
    def test_card_coverage(self):
        self.b['new']['L7'].pop('g')
        with self.assertRaises(ValueError):assess(self.b)
    def test_note_coverage(self):
        self.b['facts'].pop('k2')
        with self.assertRaises(ValueError):assess(self.b)
    def test_missing_reason(self):
        self.b['facts']['v3']['reason']=None
        with self.assertRaises(ValueError):assess(self.b)
    def test_bad_quote(self):
        self.b['facts']['j7']['quotes']=['存在しない語']
        with self.assertRaises(ValueError):assess(self.b)
    def test_wrong_target(self):
        self.b['facts']['e6'].update(status='complete',quotes=['ゲイン補正','温度補正'])
        z=assess(self.b)['results']['M4']
        self.assertIn('e6',z['after']['unsupported'])
        self.assertEqual(z['oracle_facts']['exact'],[18,18])
    def test_reference(self):
        self.b['facts']['u4']['id']='w8'
        with self.assertRaises(ValueError):assess(self.b)
    def test_error(self):
        self.b['facts']['v3'].update(status='error',quotes=[],reason='timeout')
        self.assertIn('v3',assess(self.b)['results']['N9']['after']['failed'])
    def test_history(self):
        self.b['plan']['branches']['L7']['log'][0]['answer']='include'
        with self.assertRaises(ValueError):assess(self.b)
    def test_id(self):
        with self.assertRaises(ValueError):json.loads('{"p":0,"p":1}',object_pairs_hook=unique)
    def test_mask(self):
        a=generate(read(BASE/'inputs/seed.json'))
        for word in ['ゲイン補正','ドリフト補正','L7','M4','N9']:self.assertNotIn(word,a)
        self.assertNotIn('bad_leak',predict('t',{},[dict(id='r',rule='ok',falsifier='bad_leak')],{}))

if __name__=='__main__':
    if len(sys.argv)==3 and sys.argv[1]=='--control':
        with open(sys.argv[2],'x',encoding='utf8') as f:json.dump(control(),f,ensure_ascii=False,indent=2)
    else:unittest.main()
