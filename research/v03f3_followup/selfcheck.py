import copy,unittest
from mapping import project,verify
from postcheck import analyze,plan,read,ROOT

class FollowupTest(unittest.TestCase):
    def setUp(self):
        self.rows={'hypotheses':[dict(id='A_B',rule='r1',falsifier='f1'),dict(id='AB',rule='r2',falsifier='f2')]}
        self.sha='a'*64
    def test_no_underscore_collapse(self):
        p,m=project(self.rows,self.sha)
        self.assertEqual([r['id'] for r in p],['H01','H02'])
        self.assertEqual([r['model_label'] for r in m['bindings']],['A_B','AB'])
        verify(self.rows,self.sha,p,m)
    def test_duplicate(self):
        self.rows['hypotheses'][1]['id']='A_B'
        with self.assertRaises(ValueError):project(self.rows,self.sha)
    def test_unsupported(self):
        self.rows['hypotheses'][1]['id']='　'
        with self.assertRaises(ValueError):project(self.rows,self.sha)
    def test_invalid_text(self):
        self.rows['hypotheses'][0]['falsifier']=''
        with self.assertRaises(ValueError):project(self.rows,self.sha)
    def test_payload(self):
        p,m=project(self.rows,self.sha)
        p[0]['rule']+='x'
        with self.assertRaises(ValueError):verify(self.rows,self.sha,p,m)
    def test_stale(self):
        p,m=project(self.rows,self.sha)
        with self.assertRaises(ValueError):verify(self.rows,'b'*64,p,m)
    def test_order(self):
        p,m=project(self.rows,self.sha)
        self.rows['hypotheses'].reverse()
        with self.assertRaises(ValueError):verify(self.rows,self.sha,p,m)
    def test_replay(self):
        x=analyze()
        self.assertEqual(x,read(ROOT.parent/'v03f3_followup/manual.json'))
        self.assertEqual(x['seed_consistent'],['H01','H02','H03'])
    def test_shared_bias(self):
        x=analyze()
        self.assertEqual(x['branches']['N9']['contradicted_by'],{'H02':['p2','p4']})
        self.assertEqual(x['branches']['M4']['contradicted_by'],{'H03':['p3']})
        self.assertEqual(x['branches']['L7']['fully_matching'],['H02'])
    def test_no_implicit_match(self):
        x=analyze()
        x['old']['H02']['p2']='unsure'
        x['plan']=plan(x['old'],read(ROOT/'inputs/seed.json'),read(ROOT/'inputs/probes.json')['cards'],read(ROOT/'review/answers.json'))
        self.assertEqual(analyze(x)['branches']['L7']['diagnosis'],'insufficient_predictions')
    def test_cards(self):
        x=analyze()
        self.assertEqual([x['branches'][w]['after']['hits'] for w in ['L7','M4','N9']],[8,7,4])
    def test_rewrite(self):
        x=analyze();x['plan']={}
        with self.assertRaises(ValueError):analyze(x)
if __name__=='__main__':unittest.main()
