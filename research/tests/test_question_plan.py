import unittest,tempfile
from pathlib import Path
from phase4_io import KIT,read,store,digest,verify,publish,isolated,ROOT
from review_phase4a import validate
from question_plan import select, step, restore, outcome
from rule_space import predict,search
from demo_synthesis import trial

CFG=read(KIT/"inputs/4b/search.json")
DATA=read(KIT/"inputs/common/confirmations.json")
Q=read(KIT/"inputs/4b/questions.json")["items"]


def job(p="M4",policy="split",budget=3):
    data=dict(config=CFG,purpose=p,scope=DATA["scope"],facts=DATA["purposes"][p])
    return dict(pool=predict(data),questions=Q,policy=policy,budget=budget,answers=[],withdraw=[],parent=None)


def reply(d,value="include",ref="aa"):
    chosen=step(d)
    return dict(purpose=d["pool"]["purpose"],qid=chosen["selected"],answer=value,ref=ref)


class Plan(unittest.TestCase):
    def test_B01_review(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as t:
            p=Path(t)
            with self.assertRaises(FileNotFoundError):validate(p)
            store(p/"gate.json",{"pass":False})
            with self.assertRaises(ValueError):validate(p)
            with tempfile.TemporaryDirectory(dir=ROOT) as s:
                f=Path(s)
                store(f/"gate.json",{"pass":True,"phase":"4A","run":f.name,"artifacts":{"x":"wrong"}})
                store(f/"x",{})
                with self.assertRaises(ValueError):validate(f)

    def test_B08_trials(self):
        for p in CFG["purposes"]:
            pool=job(p)["pool"]
            for policy in CFG["policies"]:
                for budget in CFG["budgets"]:
                    d=dict(pool=pool,questions=Q,policy=policy,budget=budget,answers=[],withdraw=[],parent=None)
                    ids=set()
                    while (s:=step(d))["selected"]:
                        self.assertEqual(s,step(dict(d,questions=Q[::-1])))
                        self.assertNotIn(s["selected"],ids)
                        ids.add(s["selected"])
                        d["answers"].append(reply(d,ref=str(len(ids))))
                        d["parent"]=s["snapshot_id"]
                    self.assertEqual(s["cost"],len(ids))
                    self.assertLessEqual(len(ids),budget)

    def test_B09_challenge(self):
        table={"aa":{"power":0,"size":2},"bb":{"power":1,"size":1}}
        initial={"aa":0,"bb":2}
        self.assertEqual(select("reserve",table,initial,1,1,2),"aa")
        self.assertEqual(select("challenge",table,initial,1,1,2),"bb")
        table["bb"]["power"]=0
        self.assertIsNone(select("split",table,initial,1,1,1))
        self.assertEqual(select("challenge",table,initial,1,1,1),"bb")
        self.assertEqual(select("challenge",table,initial,1,1,2),"bb")

    def test_B10_answers(self):
        d=job(policy="challenge")
        first=step(d)
        for value,reason in [("unknown","unconfirmed"),("conditional","conditional"),("error","unavailable"),
                             ("bad","invalid"),("conflict","evidence_conflict")]:
            a=reply(d,value)
            out=step(dict(d,answers=[a]))
            self.assertEqual((out["stop"],out["cost"],out["facts"]),(reason,1,12))
            self.assertEqual(step(d),first)
        a=reply(d)
        t=dict(d,answers=[a])
        b=reply(t)
        self.assertEqual(step(dict(d,answers=[a,b]))["stop"],"id_reuse")
        self.assertEqual(step(dict(d,answers=[dict(a,purpose="other")]))["stop"],"invalid")
        # Separate staged responder, invented labels. Change future or unasked replies only.
        pool=d["pool"]
        with tempfile.TemporaryDirectory(dir=ROOT) as t:
            def simulate(case,changed):
                folder=Path(t)/case
                folder.mkdir()
                source=folder/"sim.json"
                table={q["id"]:("exclude" if q["id"] in changed else "include") for q in Q}
                store(source,dict(synthetic=True,answers={pool["purpose"]:table}))
                return trial(folder,"unit",pool,Q,"challenge",2,source)[0]
            base=simulate("base",[])
            asked=[s["before"]["selected"] for s in base[:-1]]
            later=simulate("future",[asked[1]])
            unused=simulate("unused",[q["id"] for q in Q if q["id"] not in asked])
            self.assertEqual([s["before"] for s in base[:2]],[s["before"] for s in later[:2]])
            self.assertNotEqual(base[-1]["before"]["ids"],later[-1]["before"]["ids"])
            self.assertEqual([s["before"] for s in base],[s["before"] for s in unused])
            def final(h):
                vectors=[pool["groups"][k]["bits"] for k in h[-1]["before"]["ids"]]
                return [outcome(vectors,i) for i in range(24)]
            self.assertEqual(final(base),final(unused))

    def test_B11_withdrawal(self):
        d=job()
        before=step(d)
        a=reply(d)
        fixed=step(dict(d,answers=[a]))
        new=step(dict(d,answers=[a],withdraw=[a["ref"]],parent=fixed["snapshot_id"]))
        self.assertLess(len(fixed["ids"]),len(new["ids"]))
        self.assertEqual(new["ids"],before["ids"])
        self.assertEqual(step(d),before)
        with self.assertRaises(ValueError):restore(fixed,new["snapshot_id"])
        self.assertEqual(restore(fixed,None,historical=True),fixed["ids"])
        older=step(dict(d,withdraw=[d["pool"]["evidence"][0]["id"]]))
        self.assertNotEqual(older["ids"],before["ids"])

    def test_B12_isolated(self):
        info=isolated("question_plan",["rule_space.py","question_plan.py"],job())
        self.assertEqual(set(info["files"]),{"input.json","question_plan.py","rule_space.py","phase4_io.py"})
        self.assertEqual(set(info["files"]),set(info["reads"]))
        self.assertEqual(info["output"],step(job()))

    def test_B13_projection(self):
        for bits,expected in [([],"hold"),(["01","11"],"hold"),(["10","11"],"include"),(["01"],"exclude")]:
            self.assertEqual(outcome(bits,0)["answer"],expected)
        rows=DATA["purposes"]["N9"]
        remap=dict(zip(CFG["known_symbols"],"AZX"))
        alt=[dict(r,methods=[remap.get(m,m) for m in r["methods"]]) for r in rows[::-1]]
        self.assertEqual(set(search(CFG,rows)["rules"]),set(search(dict(CFG,known_symbols=list("AZX")),alt)["rules"]))

    def test_B14_seal(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as t:
            p=Path(t)
            publish(p,{"test.json":step(job())})
            verify(p)
            with self.assertRaises(FileExistsError):store(p/"test.json",{})
            (p/"test.json").write_bytes(b"{}")
            with self.assertRaises(ValueError):verify(p)
