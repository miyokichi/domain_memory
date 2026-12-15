"""Interface checks use fictitious snapshots and a different alphabet, never T1."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

from phase4_io import FLAGS,ROOT,store,read,hashed,digest,verify
from transfer_t1 import dispatch, validate_path, finish
from transfer_projection import project, Invalid


def fixture():
    basis=dict(FLAGS,known=["A","C","F"],other=[0,1,2,3],blocked=[i for i in range(32) if i%4!=3]+[3],
               excluded_ids=["already-used"],fit="f"*64,snapshots={})
    for i in range(27):
        vectors=[[],["0"*32,"1"*32],["0"*32],["1"*32]][i%4]
        basis["snapshots"]["branch-"+str(i)]=dict(snapshot_id=digest(["fixture",i]),
                    vectors={digest(["fake",i,v]):v for v in vectors})
    source=dict(synthetic=True,items=[
        dict(id="mock-"+str(i),methods=["foo","bar","baz"]+list(extra),complete=True)
        for i,extra in enumerate(["AC","ACF","AF","A","CF","C"])])
    return basis,source


class Interface(unittest.TestCase):
    def test_hold_and_unanimity(self):
        basis,data=fixture()
        rows=project(basis,data)
        self.assertEqual(len(rows),162)
        sample={r["series"]:r for r in rows if r["input_id"]=="mock-0"}
        for i,want in enumerate([("hold","no_candidate"),("hold","disagreement"),
                                 ("exclude","unanimous_hypothesis"),("include","unanimous_hypothesis")]):
            r=sample["branch-"+str(i)]
            self.assertEqual((r["prediction"],r["basis"]),want)
            self.assertEqual(r["status"],"ok")

    def test_closed_inputs(self):
        basis,data=fixture()
        for extra in [{"answer":"include"},{"complete":False},{"methods":["x","x"]},
                      {"methods":["x","y","z","w"]},{"id":"already-used"},{"id":"mock-1"}]:
            bad=deepcopy(data)
            bad["items"][0].update(extra)
            with self.assertRaises(Invalid):project(basis,bad)
        for bad in (dict(data,labels=[]),dict(data,synthetic=False),dict(data,items=data["items"][:-1])):
            with self.assertRaises(Invalid):project(basis,bad)

    def test_overlap(self):
        basis,data=fixture()
        for methods in (["a","b"],["A","C","q","r","s"],["q","r","s"]):
            bad=deepcopy(data)
            bad["items"][-1]["methods"]=methods
            with self.assertRaises(Invalid):project(basis,bad)

    def test_corrupt_vector(self):
        basis,data=fixture()
        basis["snapshots"]["branch-0"]["vectors"]={"x":"000"}
        with self.assertRaises(Invalid):project(basis,data)

    def test_state_lookup_independent_of_spelling_and_order(self):
        basis,data=fixture()
        vector="".join("1" if i==27 else "0" for i in range(32))
        basis["snapshots"]["branch-3"]["vectors"]={digest(vector):vector}
        def selected(x):
            return {r["input_id"]:r["prediction"] for r in project(basis,x) if r["series"]=="branch-3"}
        first=selected(data)
        self.assertEqual([k for k,v in first.items() if v=="include"],["mock-0"])
        data["items"].reverse()
        for row in data["items"]:
            row["methods"]=["bar","baz","else"]+row["methods"][3:][::-1]
        self.assertEqual(first,selected(data))

    def test_file_boundary(self):
        for name in ("../other.json","v04c_start/scoring/x.json","//elsewhere/share/x.json",
                     "v04c_start/transfer/../scoring/x.json","v04c_start/transfer/name.json:alt"):
            with self.assertRaises(ValueError):validate_path(name)

    def test_child_and_disposable_seal(self):
        b,x=fixture()
        with tempfile.TemporaryDirectory(dir=ROOT) as t:
            tmp=Path(t)/"isolated"
            tmp.mkdir()
            out=Path(t)/"test-only"
            out.mkdir()
            path=Path(t)/"mock.json"
            pin=store(path,x)
            receipt=dispatch(b,path,pin,tmp)
            self.assertEqual(receipt["rows"],162)
            self.assertEqual(receipt["reads"],["basis","input"])
            finish(tmp,out,receipt,b["fit"],"a"*64)
            s=verify(out,"prediction_seal.json")
            self.assertEqual(s["input_sha256"],pin)
            result=read(out/"predictions.json")
            self.assertEqual(result["rows"],project(b,x))
            self.assertNotIn("foo",(out/"predictions.json").read_text(encoding="utf8"))
            with self.assertRaises(ValueError):finish(tmp,out,receipt,b["fit"],"a"*64)

    def test_failed_digest_and_duplicate_key(self):
        b,x=fixture()
        with tempfile.TemporaryDirectory(dir=ROOT) as t:
            tmp=Path(t)
            path=tmp/"mock.json"
            store(path,x)
            duplicate=tmp/"dup.json"
            duplicate.write_bytes(b'{"synthetic":true,"synthetic":true,"items":[]}')
            for src,h,reason in ((path,"0"*64,"input_hash"),(duplicate,hashed(duplicate),"duplicate_key")):
                with tempfile.TemporaryDirectory(dir=tmp) as u:
                    with self.assertRaisesRegex(ValueError,reason):dispatch(b,src,h,Path(u))
                    self.assertFalse((Path(u)/"predictions.json").exists())
