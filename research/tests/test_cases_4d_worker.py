from copy import deepcopy
from hashlib import sha256
import unittest
from phase4_io import digest, parse
from case_dev_4d import example, generate, dev_stages
from case_scope_4d import initial, POLICIES
from case_control_4d import run, job_for, snapshot_job, evaluate, batch, commit, atomic, verify_record
from case_worker_4d import predict
from pathlib import Path
from tempfile import TemporaryDirectory


class Boundary(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = example("P01")
        cls.data = generate(cls.spec)
        cls.state = initial()
        cls.head = digest(cls.state)
        cls.job = job_for(cls.state,cls.head,"D",cls.spec["meta"],cls.data,sha256(cls.data).hexdigest())

    def test_worker_allowlist(self):
        result,audit = run(self.job)
        self.assertEqual(result["numeric"]["margin_nm"],"-9")
        self.assertTrue(all("dev" not in k and "excel" not in k and "score" not in k
                            for k in audit["reads"]))
        self.assertIn("input.json",audit["reads"])
        self.assertEqual(set(audit["reads"]),set(audit["hashes"]))
        self.assertEqual(audit["result"],digest(result))

    def test_malformed_and_injected(self):
        for field in ("truth","future","other_policy"):
            with self.assertRaises(ValueError):
                predict(dict(self.job,**{field:[]}))
        for k,v in [("case_id",1),("case_id","wrong"),("source_id","other"),
                    ("source_sha256","0"*64),("knowledge_as_of","V5")]:
            bad = deepcopy(self.job)
            bad["request"][k] = v
            with self.assertRaises(ValueError):
                predict(bad)
        with self.assertRaises(ValueError):
            predict(dict(self.job,policy="Z"))
        with self.assertRaises(ValueError):
            predict(dict(self.job,state=dict(self.state,scoring=True)))
        for bad in ['{"id":0,"id":1}','{"n":NaN}']:
            with self.assertRaises(ValueError):
                parse(bad)

    def test_failures_even_hold(self):
        for p in POLICIES:
            data = b"broken"
            j = job_for(self.state,self.head,p,self.spec["meta"],data,sha256(data).hexdigest())
            row = predict(j)
            self.assertEqual(row["execution_status"],"error")
            self.assertIsNone(row["numeric"])
            self.assertIsNone(row["hold_reason"])
        with self.assertRaises(ValueError):
            job_for(self.state,self.head,"D",self.spec["meta"],self.data,"0"*64)

    def test_snapshot_replay(self):
        obj,_ = run(snapshot_job(self.state,self.head))
        self.assertEqual(obj["state"],self.state)
        self.assertEqual(obj["next"]["question"],"Q1")
        with self.assertRaises(ValueError):
            predict(snapshot_job(self.state,digest(dev_stages()[-1])))

    def test_before_staging(self):
        for bad in [dict(self.job,truth="dummy"),
                    dict(self.job,request=dict(self.job["request"],other_policy=True)),
                    dict(self.job,state=dict(self.state,extra=True)),
                    dict(self.job,policy="invalid")]:
            with self.assertRaisesRegex(ValueError,"before staging"):
                run(bad)

    def test_missing_file_and_old_head(self):
        rows = batch(self.state,self.head,self.spec["meta"],None,None,lambda:self.head)
        for p in POLICIES:
            self.assertEqual(rows[p]["prediction"]["execution_status"],"error")
            self.assertIsNone(rows[p]["prediction"]["numeric"])
        with self.assertRaises(ValueError):
            batch(self.state,self.head,self.spec["meta"],None,None,lambda:"stale")

    def test_common_inputs_and_last_moment_change(self):
        rows = batch(self.state,self.head,self.spec["meta"],self.data,sha256(self.data).hexdigest(),
                     lambda:self.head)
        self.assertEqual(set(rows),set(POLICIES))
        self.assertEqual({row["prediction"]["source_refs"]["source_sha256"] for row in rows.values()},
                         {sha256(self.data).hexdigest()})
        with self.assertRaises(ValueError):
            evaluate(self.job,lambda:digest(dev_stages()[1]))
        with self.assertRaises(ValueError):
            commit(self.state,self.head,[],lambda:"not-current")

    def test_no_overwrite_or_reparent(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            h = atomic(root,"item.json",{"n":2})
            a = atomic(root,"seal.json",dict(parent="earlier",files={"item.json":h}))
            verify_record(root,"seal.json",a,"earlier")
            with self.assertRaises(ValueError):
                verify_record(root,"seal.json",a,"other")
            with self.assertRaises((ValueError,FileExistsError)):
                atomic(root,"item.json",{"n":3})
            (root/"item.json").write_bytes(b"{}")
            with self.assertRaises(ValueError):
                verify_record(root,"seal.json",a,"earlier")
