import unittest
from lab.read_fixture import run
from score import evaluate

class TestFixture(unittest.TestCase):
    def setUp(self):
        self.case=run()
    def test_literal(self):
        x=evaluate(self.case)
        self.assertEqual(x['matched_total']['attributes'],[12,16])
        self.assertEqual(x['matched_total']['complete_pairs'],[4,8])
        self.assertEqual(set(x['errors']),{'M25','M26','M27','M28'})
    def test_links(self):
        self.case['mode']='links_only'
        for r in self.case['rows']: r.pop('features',None)
        self.assertEqual(evaluate(self.case)['errors'],{})
    def test_wrong_cell(self):
        self.case['rows'][0]['cell']='測定結果!E9'
        self.assertEqual(evaluate(self.case)['matched_total']['linked'],[7,8])
    def test_not_unique(self):
        self.case['rows'].append(self.case['rows'][0])
        with self.assertRaises(ValueError): evaluate(self.case)
    def test_illegal_decision(self):
        self.case['rows'][0]['selected']=True
        self.assertIn('scope_violation',evaluate(self.case)['errors']['M21'])
    def test_wrong_version(self):
        self.case['sha256']='0'*64
        with self.assertRaises(ValueError): evaluate(self.case)
    def test_missing(self):
        self.case['rows'].pop()
        with self.assertRaises(ValueError): evaluate(self.case)

if __name__=='__main__': unittest.main()
