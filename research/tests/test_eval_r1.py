"""DEV-E0 public examples, with no access to evaluation inputs."""
from pathlib import Path
import sys,unittest,tempfile,subprocess,json,hashlib,shutil
if __name__=="__main__":
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import home_eval_r1 as cli
import eval_r1_worker as w
from phase4_io import ROOT,digest,hashed,read,canonical,reduced_env
from case_excel_4d import workbook
from case_scope_4d import FIXED


def book(cid="MINI",scope="PBN1",value="0.2000",unit="μm",issue=""):
    meta=dict(FIXED,case_id=cid,source_id="EX-"+cid,lot_id="MINI-LOT",purpose=scope[0],
              family=scope[1],mode=scope[2],head=scope[3],knowledge_as_of="")
    if issue=="no_time":
        del meta["knowledge_as_of"]
    key=["MINI-LOT","1"]
    rows=[key+["設計値","CD","250","nm",""],key+["実測","CD","210","nm","a"],
          key+["実測","CD",value,unit,"b"]]
    notes=[key+["a","対象Viaの上部で測定した平均値。"],key+["b","対象Viaの底部で測定した最小値。"]]
    if issue=="conflict":
        notes.append(key+["b","対象Viaの底部で測定した平均値。"])
    if issue=="missing":
        notes.pop()
    if issue=="stale":
        notes[1][1]="0"
    if issue=="multi":
        notes[0][-1]="対象Viaの底部で測定した平均値。"
    return workbook(dict(meta=meta,rows=rows,notes=notes,reverse=False))


def event(key,**values):
    return dict(synthetic=True,source="LAB-NOTE-"+key,text="開発試験の合成確認 "+key,
                event=dict(synthetic=True,event_id=key,**values))


def predict(mode,raw,events=(),cid="MINI"):
    memory=w.snapshot(mode,list(events))
    return w.predict(cli.query(mode,memory,raw,cid,"D01","LABSESSION"))


class Worker(unittest.TestCase):
    def test_header_without_embedded_time(self):
        obj=book(scope="PAN1",issue="no_time")
        out=predict("E2",obj)
        self.assertEqual(out["row"]["decision"],"OK")
        self.assertEqual(out["audit"]["observations"][1]["notes"][0]["sha256"],hashlib.sha256(obj).hexdigest())
        self.assertEqual(out["audit"]["time_origin"],"external_only")

    def test_scope_filtered_raw_is_not_derived_memory(self):
        series=[event("Anything",scope="PAR1",selector="T"),
                event("R1",scope="PBN*",selector="B"),
                event("Separate",kind="limit",scope="PBN2",new_rule_id="L2",limit_nm="210",replaces="L1"),
                event("R2",kind="limit",scope="PBN1",new_rule_id="L3",limit_nm="202",replaces="L1")]
        a,b=[predict(m,book(),series) for m in ("E1","E2")]
        self.assertEqual(a["audit"]["retrieved"],["R1","R2"])
        self.assertEqual(a["row"]["answer"],b["row"]["answer"])
        self.assertEqual(a["row"]["answer"]["rule"],"L3")
        self.assertEqual(set(w.snapshot("E1",series)),{"mode","seed","raw"})
        self.assertEqual(predict("E0",book(),series)["audit"]["evidence"],[])

    def test_aliases_and_raw_values(self):
        for unit,value in [("um","0.2000"),("µm","0.200"),("μm","0.20"),("nm","200")]:
            for mode in w.MODES:
                result=predict(mode,book(scope="PAN1",unit=unit,value=value))
                row=result["row"]
                self.assertEqual(row["decision"],"OK")
                self.assertIsNone(row["reason"])
                self.assertEqual(row["answer"],dict(value=value,unit=unit,limit="200",margin="0",
                    rule="L1",cell="測定結果!E4",note="注記台帳!D3",quote="対象Viaの底部で測定した最小値。",
                    paths=[["K01","L1"]]))
                self.assertEqual(len(result["audit"]["observations"]),2)

    def test_unknown_and_error(self):
        for cause in ["conflict","stale","multi","missing"]:
            self.assertEqual(predict("E1",book(scope="PAN1",issue=cause))["row"]["reason"],cause)
        for overrides,why in [({"scope":"PAN1","unit":"mm"},"invalid_unit"),
                              ({"scope":"PAN1","value":"2e-1"},"incomplete"),({},"no_basis"),
                              ({"scope":"PAN3"},"out_of_scope")]:
            row=predict("E0",book(**overrides))["row"]
            self.assertEqual((row["decision"],row["reason"],row["answer"]),("UNKNOWN",why,None))
        row=predict("E2",b"broken")["row"]
        self.assertEqual(row["decision"],"ERROR")
        self.assertTrue(row["reason"])
        self.assertIsNone(row["answer"])

    def test_equivalent_paths_and_retrieval(self):
        events=[event("R1",scope="PBN1",selector="B"),event("R2",scope="PBN1",selector="B"),
                event("Other",scope="PAR2",selector="T"),
                event("X",kind="limit",scope="PBN1",new_rule_id="LX",limit_nm="201",replaces="L1")]
        for m in ("E1","E2"):
            out=predict(m,book(),events)
            self.assertEqual(out["row"]["answer"]["paths"],[["R1","X"],["R2","X"]])
            self.assertEqual(out["row"]["decision"],"NG")
            self.assertNotIn("Other",out["audit"]["used_ids"])
            self.assertEqual(out["audit"]["raw_sha256"],digest(events))
            revoke=event("gone",kind="revoke",target_event_id="R1")
            self.assertEqual(predict(m,book(),events+[revoke])["row"]["answer"]["paths"],[["R2","X"]])
            correct=event("replace",kind="correct",target_event_id="R2",scope="PBN1",selector="T")
            self.assertEqual(predict(m,book(),events+[revoke,correct])["row"]["answer"]["paths"],[["X","replace"]])
            self.assertEqual(predict(m,book(),events+[correct])["row"]["reason"],"conflict")
        self.assertEqual(w.snapshot("E0",events),w.snapshot("E0",[]))
        self.assertNotIn("state",w.snapshot("E1",events))
        self.assertIn("state",w.snapshot("E2",events))

    def test_injection_and_wrong_source(self):
        job=cli.query("E0",w.snapshot("E0",[]),book(),"MINI","u","s")
        for key in ("gold","labels","future","other_prediction"):
            with self.assertRaises(ValueError):
                w.predict(dict(job,**{key:{}}))
        with self.assertRaises(ValueError):
            w.predict(dict(job,sha="0"*64))
        with self.assertRaises(ValueError):
            w.snapshot("E2",[dict(event("bad",scope="PBN1",selector="B"),answer="yes")])
        self.assertEqual(w.predict(dict(job,case="another"))["row"]["decision"],"ERROR")


class Workflow(unittest.TestCase):
    def test_fresh_processes(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as d:
            work=Path(d)
            for f in cli.PROGRAM:
                shutil.copyfile(ROOT/f,work/f)
            def invoke(*args,ok=True):
                p=subprocess.run([sys.executable,"-I","-S","-B","-X","utf8","home_eval_r1.py",*args],
                                 env=reduced_env(work),cwd=work,capture_output=True,timeout=30)
                self.assertEqual(p.returncode==0,ok,p.stderr)
                if ok:
                    return json.loads(p.stdout)
            pin=invoke("seal")["sha256"]
            def call(op,*args,ok=True):
                return invoke(op,"--program-sha256",pin,"--run","lab",*args,ok=ok)
            src=work/"eval_r1_input/lab"
            src.mkdir(parents=True)
            def supply(name,data):
                (src/name).write_bytes(data)
                return ["--input",name,"--sha256",hashed(src/name)]
            start=call("init")
            reg=supply("lab.xlsx",book())
            call("register","--case","MINI",*reg)
            def ask(key,ok=True):
                return call("predict","--case","MINI","--id",key,"--session","dev-"+key,ok=ok)
            self.assertEqual([r["decision"] for r in ask("z0")],["UNKNOWN"]*3)
            call("event",*supply("first.json",canonical(event("R1",scope="PBN1",selector="B"))))
            state=call("snapshot")
            path=work/"results/home_eval_r1/lab/000003/E1.json"
            backup=path.read_bytes()
            path.write_bytes(backup+b" ")
            call("snapshot",ok=False)
            path.write_bytes(backup)
            self.assertNotEqual(start["head"],state["head"])
            self.assertEqual(call("restore","--head",state["head"])["head"],state["head"])
            call("restore","--head",start["head"],ok=False)
            self.assertEqual([r["decision"] for r in ask("z1")],["UNKNOWN","OK","OK"])
            ask("z1",ok=False)
            call("event",*supply("second.json",canonical(event("L",kind="limit",scope="PBN1",
                 new_rule_id="L2",limit_nm="201",replaces="L1"))))
            self.assertEqual([r["decision"] for r in ask("z2")],["UNKNOWN","NG","NG"])
            call("event",*supply("last.json",canonical(event("V",kind="revoke",target_event_id="R1"))))
            self.assertEqual([r["decision"] for r in ask("z3")],["UNKNOWN"]*3)
            call("event",*supply("extra.json",canonical(dict(event("extra",scope="PAN1",selector="B"),
                                                          future=True))),ok=False)
            call("register","--case","elsewhere","--input","../lab.xlsx","--sha256",reg[-1],ok=False)
            call("finish")
            self.assertTrue(call("verify")["verified"])
            out=work/"results/home_eval_r1/lab"
            self.assertEqual(len(read(out/"predictions.json")),12)
            self.assertEqual(len(read(out/"audit.json")["rows"]),12)
            ask("post",ok=False)
            with (out/"predictions.json").open("ab") as f:
                f.write(b" ")
            call("verify",ok=False)


if __name__=="__main__":
    unittest.main()
