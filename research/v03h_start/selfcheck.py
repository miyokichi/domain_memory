"""Run only in the scoring environment."""
from lab.rules import validate,vote,consensus,unique
from lab.controls import fixture,exprs
from score import score,pools,load
from prompt import build
import unittest,sys,json
class Tests(unittest.TestCase):
    def test_exact(self):
        z=score(fixture())
        self.assertEqual(z['M4/full']['extended']['numeric']['right_numeric'],7)
        self.assertEqual(z['N9/full']['extended']['numeric']['false_numeric'],0)
        self.assertEqual(z['L7/control']['extended']['numeric']['right_numeric'],4)
    def test_no_false_victory(self):
        z=score(fixture())['N9/minus']['extended']
        self.assertEqual(z['numeric']['false_numeric'],0)
        self.assertEqual(z['fresh']['hold'],16)
        self.assertIsNone(z['fresh']['precision'])
    def test_two_rules(self):
        for k in ('M4/full','N9/full'):
            z=pools(k[:2],exprs()[k])
            self.assertEqual([len(a) for a in z.values()],[2,2,1])
    def test_new(self):
        for k,v in score(fixture()).items():
            if 'minus' not in k:self.assertEqual(v['extended']['fresh']['correct'],16)
    def test_vote(self):self.assertEqual(vote(['size','eq',2],['B','Z']),'include')
    def test_set(self):self.assertEqual(vote(['has','B'],['Z','B']),vote(['has','B'],['B','Z']))
    def test_no_empty_consensus(self):self.assertEqual(consensus([],[]),'hold')
    def test_no_bool(self):
        with self.assertRaises(ValueError):validate(['size','eq',True])
    def test_future(self):
        with self.assertRaises(ValueError):validate(['has','X'])
    def test_bad_branch(self):
        with self.assertRaises(ValueError):vote(['any',['has','T'],['run','foo']],['T'])
    def test_too_big(self):
        with self.assertRaises(ValueError):validate(['all']+[['all']+[['has','D']]*6]*5)
    def test_depth(self):
        e=['has','D']
        for _ in range(6):e=['not',e]
        with self.assertRaises(ValueError):validate(e)
    def test_overlap(self):
        with self.assertRaises(ValueError):vote(['has','D'],['B','B'])
    def test_dup(self):
        with self.assertRaises(ValueError):json.loads('{"x":0,"x":1}',object_pairs_hook=unique)
    def test_tampered(self):
        x=fixture();x['M4/full']['stages']['verified']['legacy']['a']='include'
        with self.assertRaises(ValueError):score(x)
    def test_false_numeric(self):
        x=fixture();x['M4/full']['stages']['extended']['decisions']['J09']=['OK','50']
        with self.assertRaises(ValueError):score(x)
    def test_control(self):
        x=fixture();x['L7/control']['expressions']=[]
        with self.assertRaises(ValueError):score(x)
    def test_disjoint(self):
        a=load('final/cards.json')
        A={frozenset(v) for v in a['legacy'].values()}
        B={frozenset(v) for v in a['fresh'].values()}
        self.assertEqual((len(A),len(B),len(A&B)),(8,16,0))
    def test_failure(self):
        f=fixture();f['M4/minus']={'error':'invalid_envelope'}
        self.assertIsNone(score(f)['M4/minus']['metrics'])
    def test_ambiguity(self):
        # Same observed answers, even after E. A stricter size limit fails on a new combination.
        e=['all',exprs()['M4/full'][1],['size','le',3]]
        self.assertEqual(len(pools('M4',[e])['extended']),1)
        self.assertEqual(vote(e,['X','T','B','D']),'exclude')
    def test_groups(self):
        g=score(fixture())['M4/full']['extended']['fresh_groups']
        self.assertEqual([g[k]['correct'] for k in ('same_as_E','same_as_G','two_new')],[4,4,8])
    def test_input(self):
        x=load('inputs/initial.json')
        p=build(x['symbols'],x['seed'],[])
        for token in ['M4','N9','照度補正','ゲイン補正','照射角補正']:self.assertNotIn(token,p)
if __name__=='__main__':
    if len(sys.argv)==3 and sys.argv[1]=='--control':
        with open(sys.argv[2],'x',encoding='utf8') as out:json.dump(fixture(),out,indent=2)
    else:unittest.main()
