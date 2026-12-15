import unittest
from phase4_io import KIT, read, digest
from rule_space import states, feature, vector, search
from audit_space import enumerate_sets

CFG=read(KIT/"inputs/4b/search.json")
DATA=read(KIT/"inputs/common/confirmations.json")
SMALL=dict(CFG,known_symbols=["a"],other_counts=[0],atoms=["has"],size_eq=[],max_literals_per_term=1,max_terms=1)


def fact(i,methods,answer="include"):
    return dict(id=str(i),methods=methods,answer=answer,ref="test/"+str(i))


class Rules(unittest.TestCase):
    def test_B02_features(self):
        d=states(CFG)
        self.assertEqual((24,[0,0,0,0],[1,1,1,2]),(len(set(map(tuple,d))),d[0],d[-1]))
        self.assertEqual(feature(CFG,["a","T","x"]),feature(CFG,["x","a","T"]))
        self.assertEqual(feature(CFG,["x","a","T"]),[0,1,0,2])
        for methods in (["a","a"],[""],[False],None,[]):
            with self.assertRaises(ValueError):feature(CFG,methods)
        for status in ("partial","unknown","conflict"):
            with self.assertRaises(ValueError):feature(CFG,["B"],status)
        with self.assertRaisesRegex(ValueError,"out_of_domain"):feature(CFG,list("xyz"))

    def test_B03_rules(self):
        a=["has","B",False]
        b=["size_eq",0,True]
        self.assertEqual(vector(CFG,[[a],[b]]),"0"+"1"*23)
        self.assertEqual(vector(CFG,[[a,b]]),"0"*12+"1"*12)
        self.assertEqual(feature(CFG,[],unmodified=True),[0]*4)
        for r in ([],[[]],[[a,a]],[[a],[a]],[[a,["has","B",True]]],[[["bad","B",True]]],
                  [[["has","K",False]]],[[["size_eq",True,True]]],[[["size_eq",6,True]]],
                  [[["has","T",0]]],[[a,b,["has","D",False],["has","T",True]]]):
            with self.assertRaises(ValueError):vector(CFG,r)

    def test_B04_representatives(self):
        config=dict(CFG,known_symbols=["P"],size_eq=[0,1,2,3])
        rows=[fact(1,["P"]),fact(2,[],"exclude")]
        actual=search(config,rows)
        self.assertEqual(actual["rules"],enumerate_sets(config,rows)[0])
        for bits,r in actual["rules"].items():self.assertEqual(vector(config,r),bits)

    def test_B05_exhaustive(self):
        for rows in DATA["purposes"].values():
            pool=search(CFG,rows)
            self.assertEqual(pool["rules"],enumerate_sets(CFG,rows)[0])
            dup=dict(rows[0],id="other")
            self.assertEqual(pool["rules"],search(CFG,[dup,*reversed(rows)])["rules"])

    def test_B06_split(self):
        rows=DATA["purposes"]["M4"]
        q=read(KIT/"inputs/4b/questions.json")["items"][0]
        i=states(CFG).index(feature(CFG,q["methods"]))
        self.assertEqual({x[i] for x in search(CFG,rows)["rules"]},{"0","1"})

    def test_B07_stop(self):
        a=fact(1,["Y"])
        for methods,label in ((["Y"],"evidence_conflict"),(["Z"],"representation_gap")):
            out=search(CFG,[a,fact(2,methods,"exclude")])
            self.assertEqual((out["status"],out["core"]),(label,["1","2"]))
        gap=search(SMALL,[fact(1,[]),fact(2,["a"])])
        self.assertEqual((gap["status"],gap["core"]),("hypothesis_gap",["1","2"]))
        self.assertEqual(search(dict(CFG,max_term_combinations=1),[a])["status"],"search_incomplete")
