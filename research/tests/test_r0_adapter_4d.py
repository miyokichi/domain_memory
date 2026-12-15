"""Synthetic envelopes in an empty disposable tree. No released files."""
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0,str(ROOT))
import r0_adapter_4d as a


class Envelope(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.run = self.root/a.RUN
        self.run.mkdir(parents=True)
        self.body = b"".join(b"tile-%02d  glaze  00.4700 \n"%i for i in range(22))
        self.token = b"lab.seal-EXAMPLE"
        self.program = a.sha(b"test-controller")

    def supply(self,mode):
        src,dst = (self.root/p for p in a.PATHS[mode])
        src.parent.mkdir(parents=True,exist_ok=True)
        raw = mode.encode()+b" "+self.token+b"\n"+self.body
        src.write_bytes(raw)
        return src,dst,raw

    def prediction(self,**changes):
        base = self.run/"transfer"
        (base/"bundle").mkdir(parents=True,exist_ok=True)
        sources = a.encode(dict(parent=a.T1,input_sha256=a.sha(self.body)))
        predictions = b'{"dummy":"tile"}'
        manifest = a.encode(dict(a.FLAGS,fit_sha256=a.FIT,program_sha256=a.S0,
                                 prediction_exited=True,files={"predictions.json":a.sha(predictions)}))
        values = {"transfer/source_seal.json":sources,"transfer/bundle/manifest.json":manifest,
                  "transfer/bundle/predictions.json":predictions}
        for path,data in values.items():
            (self.run/path).write_bytes(data)
        seal = dict(a.FLAGS,program=a.T1,fit_sha256=a.FIT,s0_sha256=a.S0,
                    rows=660,cases=22,prediction_exited=True,parent=a.sha(sources),
                    manifest_sha256=a.sha(manifest),files={k:a.sha(v) for k,v in values.items()})
        seal.update(changes)
        data = a.encode(seal)
        (self.run/"prediction_seal.json").write_bytes(data)
        return a.sha(data)

    def test_exact_byte_slice_and_no_leak(self):
        src,dst,raw = self.supply("t")
        report = a.adapt(self.root,"t",a.sha(raw),self.program,None)
        self.assertEqual(src.read_bytes(),raw)
        self.assertEqual(dst.read_bytes(),self.body)
        self.assertEqual(report["normalized_sha256"],a.sha(self.body))
        self.assertEqual(report["rows"],22)
        audit = (self.run/"t1_normalization.json").read_bytes()
        self.assertEqual(a.encode(report),audit)
        self.assertNotIn(self.token,audit)
        self.assertNotIn(b"glaze",audit)
        with self.assertRaises(FileExistsError):
            a.adapt(self.root,"t",a.sha(raw),self.program,None)

    def test_strict_framing(self):
        _,_,raw = self.supply("t")
        for bad in (raw[1:],b"s"+raw[1:],b"t  token\n"+self.body,b"t \n"+self.body,
                    raw[:-1],raw+b"\n",raw.replace(b"\n",b"\r\n"),
                    raw.replace(b"glaze",b"\xff"),raw+b"extra\n",
                    raw.replace(b"tile-00  glaze  00.4700 ",b""),raw.split(b"\n",1)[1]):
            with self.assertRaises(ValueError):
                a.unwrap(bad,"t")

    def test_hash_covers_header(self):
        src,dst,raw = self.supply("t")
        with self.assertRaises(ValueError):
            a.adapt(self.root,"t",a.sha(raw.replace(self.token,b"other")),self.program,None)
        self.assertFalse(dst.exists())
        self.assertEqual(src.read_bytes(),raw)

    def test_existing_destination_and_audit(self):
        _,dst,raw = self.supply("t")
        dst.parent.mkdir(exist_ok=True)
        dst.write_bytes(b"protected")
        with self.assertRaises(FileExistsError):
            a.adapt(self.root,"t",a.sha(raw),self.program,None)
        self.assertEqual(dst.read_bytes(),b"protected")
        (self.run/"s1_normalization.json").write_bytes(b"protected")
        _,target,s = self.supply("s")
        with self.assertRaises(FileExistsError):
            a.adapt(self.root,"s",a.sha(s),self.program,self.prediction())
        self.assertFalse(target.exists())

    def test_s1_gate_precedes_source_read(self):
        # No S1 file. A bad prediction must be rejected before trying to read it.
        for changes in [dict(rows=659),dict(cases=21),dict(program=self.program),
                        dict(prediction_exited=False),dict(can_publish=True)]:
            pin = self.prediction(**changes)
            with self.assertRaises(ValueError):
                a.adapt(self.root,"s",a.sha(self.body),self.program,pin)
        self.prediction()
        for bad in [None,"0"*64]:
            with self.assertRaises(ValueError):
                a.adapt(self.root,"s",a.sha(self.body),self.program,bad)

    def test_prediction_bytes_bound(self):
        pin = self.prediction()
        (self.run/"transfer/bundle/predictions.json").write_bytes(b"changed")
        with self.assertRaises(ValueError):
            a.adapt(self.root,"s",a.sha(self.body),self.program,pin)

    def test_s1_only_after_gate(self):
        src,dst,raw = self.supply("s")
        pin = self.prediction()
        report = a.adapt(self.root,"s",a.sha(raw),self.program,pin)
        self.assertEqual(report["prediction_seal_sha256"],pin)
        self.assertEqual(dst.read_bytes(),self.body)
        self.assertEqual(src.read_bytes(),raw)
        self.assertNotIn(self.token,a.encode(report))
        self.assertNotIn(b"glaze",a.encode(report))


if __name__=="__main__":
    unittest.main()
