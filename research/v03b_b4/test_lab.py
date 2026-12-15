import unittest
from itertools import product
from lab import compare, digest, load, run, cover, rank


class ReferenceTests(unittest.TestCase):
    def setUp(self):
        self.args=[load('inputs/'+k+'.json') for k in ('definitions','domain','observations','initial','probes')]

    def test_two_objectives(self):
        r=compare(*self.args)
        self.assertEqual((r['first'],r['full_plan']),('c',dict(cost=5,individual_decisions=2,probes=['cd'])))
        self.assertEqual([p['separated'] for p in r['ranked']],[4,4,6])

    def test_partial_answer(self):
        r=run()[7]
        self.assertEqual(r['full_plan']['cost'],3)
        self.assertEqual(r['first'],'d')

    def test_incomplete_cover(self):
        self.args[-1]=self.args[-1][:1]
        r=compare(*self.args)
        self.assertIsNone(r['full_plan'])
        self.assertEqual(r['first'],'c')

    def test_renamed_attributes(self):
        before=compare(*self.args)
        defs,domain,obs,labels,_=self.args
        new=['pH_case','flag']
        for d,name in zip(defs['definitions'],new):
            d['temporary_id']=name
            d['proposed_name']=name
        domain.update(axes=new,definition_sha256=digest(defs))
        for item in obs:
            item.update(domain_sha256=digest(domain),features=dict(zip(new,item['features'].values())))
        for rec,item in zip(labels,obs):
            rec.update(domain_sha256=digest(domain),observation_sha256=digest(item))
        self.assertEqual(before['tables'],compare(*self.args)['tables'])

    def test_hash(self):
        self.args[0]['definitions'][0]['subject']='modified'
        with self.assertRaises(ValueError):
            compare(*self.args)

    def test_bad_quote(self):
        self.args[2][2]['text']='modified'
        with self.assertRaises(ValueError):
            compare(*self.args)

    def test_irrelevant_additions(self):
        res=run()
        for n in (9,15,17):
            self.assertEqual(res[n-1]['tables'],res[0]['tables'])

    def test_repeated_evidence(self):
        before=compare(*self.args)
        self.args[3].append(self.args[3][0])
        self.assertEqual(before,compare(*self.args))

    def test_single_label(self):
        self.args[3].pop()
        self.assertEqual(compare(*self.args)['action'],'no_confirmed_contrast')

    def test_only_free_cells_matter(self):
        for k in (2,4,8):
            tables=['10'+''.join(s) for s in product('01',repeat=k-2)]
            rows={str(i):i for i in range(k)}
            p=[dict(id=str(i),obs=[str(i)],cost=1) for i in range(k)]
            self.assertEqual(cover(tables,rows,rank(tables,rows,p))['cost'],k-2)

    def test_scope_drift(self):
        self.args[1]['scope']['revision']='2'
        with self.assertRaises(ValueError):
            compare(*self.args)

    def test_order_invariance(self):
        before=compare(*self.args)
        for data in self.args[2:]:
            data.reverse()
        self.assertEqual(before,compare(*self.args))


if __name__ == '__main__':
    unittest.main()
