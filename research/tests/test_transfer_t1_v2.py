"""T1 v2 metadata-only compatibility, using only the original mock fixture."""
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

import transfer_projection as old
import transfer_projection_v2 as new
from phase4_io import ROOT, canonical, read, store
from transfer_t1_v2 import dispatch
from test_transfer_t1 import fixture


class ScopeTests(unittest.TestCase):
    def test_prediction_equivalence(self):
        basis,data=fixture()
        reference=canonical(old.project(basis,data))
        for source in (data,dict(data,schema="mock")):
            self.assertEqual(canonical(new.project(basis,source)),reference)
            for scope in ("mock/one","仮の範囲",""):
                scoped=dict(source,scope=scope)
                with self.assertRaises(old.Invalid):old.project(basis,scoped)
                self.assertEqual(canonical(new.project(basis,scoped)),reference)

    def test_wrong_type(self):
        basis,data=fixture()
        for value in (None,False,True,0,1.5,[],{},{"answer":"include"}):
            with self.assertRaisesRegex(new.Invalid,"schema"):
                new.project(basis,dict(data,scope=value))

    def test_no_other_fields_or_labels(self):
        basis,data=fixture()
        data["scope"]="mock"
        for key in ("extra","answer","label","labels","gold","prediction"):
            with self.assertRaises(new.Invalid):new.project(basis,dict(data,**{key:"include"}))
        for key in ("scope","extra","answer","labels","gold"):
            bad=deepcopy(data)
            bad["items"][0][key]="mock"
            with self.assertRaises(new.Invalid):new.project(basis,bad)
        for bad in (dict(data,synthetic=False),dict(data,schema=1),dict(data,items=[])):
            with self.assertRaises(new.Invalid):new.project(basis,bad)

    def test_isolated_rows_equal(self):
        basis,data=fixture()
        cases=[data,dict(data,scope="metadata-only"),dict(data,scope=1),
               dict(data,scope="mock",answer="include"),dict(data,scope="mock",unknown=0)]
        with tempfile.TemporaryDirectory(dir=ROOT) as t:
            outputs=[]
            for i,case in enumerate(cases):
                path=Path(t)/f"mock{i}.json"
                pin=store(path,case)
                tmp=Path(t)/str(i)
                tmp.mkdir()
                if i>=2:
                    with self.assertRaisesRegex(ValueError,"schema"):dispatch(basis,path,pin,tmp)
                    self.assertFalse((tmp/"predictions.json").exists())
                    continue
                result=dispatch(basis,path,pin,tmp)
                self.assertEqual(result["reads"],["basis","input"])
                self.assertEqual(result["input_sha256"],pin)
                rows=read(tmp/"predictions.json")["rows"]
                self.assertEqual(len(rows),162)
                outputs.append(canonical(rows))
            self.assertEqual(outputs[0],outputs[1])
            self.assertEqual(outputs[0],canonical(old.project(basis,data)))

    def test_only_worker_change(self):
        before=(ROOT/"transfer_projection.py").read_bytes()
        after=(ROOT/"transfer_projection_v2.py").read_bytes()
        expected=before.replace(b"transfer_projection.py",b"transfer_projection_v2.py")
        expected=expected.replace(b"and set(data) in",b'and set(data)-{"scope"} in')
        expected=expected.replace(b'and data["synthetic"] is True',
                                  b'and ("scope" not in data or isinstance(data["scope"],str))\n            and data["synthetic"] is True')
        self.assertEqual(after,expected)
