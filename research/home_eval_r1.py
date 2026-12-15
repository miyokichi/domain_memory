"""DM-HOME-EVAL-1.1-R1 controller. One explicit operation per process."""
import argparse
import base64
from hashlib import sha256
from pathlib import Path
import re
import sys
import tempfile
import time

if __name__=="__main__":
    sys.path.insert(0,str(Path(__file__).resolve().parent))
from phase4_io import ROOT,FLAGS,canonical,digest,check,parse,read,hashed,isolated,store
from eval_r1_worker import identity,MODES,snapshot

WORKER=["eval_r1_worker.py","case_scope_4d.py","case_history_4d.py","case_sources_4d.py",
        "case_decision_4d.py","resume_case.py","evidence_paths.py","source_reader.py",
        "semantic_proposal.py","semantic_transfer.py","context_diff.py"]
PROGRAM=["home_eval_r1.py","phase4_io.py",*WORKER]
OUT=ROOT/"results/home_eval_r1"
PROTOCOL="DM-HOME-EVAL-1.1-R1"


def sha(data):
    return sha256(data).hexdigest()


def program():
    return dict(FLAGS,protocol=PROTOCOL,files={name:hashed(ROOT/name) for name in PROGRAM},
                permissions=dict(network=False,model=False,database=False,approval=False,
                                 worker_writes=False,worker_files=["phase4_io.py",*WORKER,"input.json"]),
                inputs=["current synthetic xlsx","current case and unit metadata","one mode snapshot"],
                modes=list(MODES),outputs=["predictions.json","audit.json","prediction_seal.json"],
                prediction_keys="id mode session version sha decision reason answer".split(),
                answer_keys="cell value unit limit rule margin note quote paths".split(),
                initial="DM-4D-1.0 synthetic K01-K04 and L1",seed=snapshot("E0",[])["seed"],
                question_budget=0,input_contract="one staged XLSX or one disclosed event per command",
                channels={"E0":["seed"],"E1":["seed","raw"],"E2":["seed","raw","state","dependencies"]},
                normalization="13 metadata rows or 14 with empty external clock; unit aliases for calculation only")


def exact(path,pin):
    check(hashed(path)==pin,"file drift")
    data=path.read_bytes()
    check(sha(data)==pin,"input drift")
    return data


def query(mode,memory,raw,cid,uid,session):
    return dict(id=uid,session=session,mode=mode,version=digest(memory),memory=memory,
                case=cid,sha=sha(raw),workbook=base64.b64encode(raw).decode("ascii"))


def predict(memories,raw,cid,uid,session,seal):
    rows,logs=[],[]
    for mode in MODES:
        start=time.perf_counter()
        job=query(mode,memories[mode],raw,cid,uid,session)
        files={f:seal["files"][f] for f in ["phase4_io.py",*WORKER]}
        files["input.json"]=sha(canonical(job)+b"\n")
        result=isolated("eval_r1_worker",WORKER,job)
        check(result["reads"]==sorted(files),"unexpected read set")
        out=result["output"]
        row=out["row"]
        check(set(row)==set(seal["prediction_keys"]) and all(row[k]==job[k]
              for k in ("mode","id","sha","session","version")),"row contract")
        check((row["decision"] in ("NG","OK") and row["reason"] is None and
               set(row["answer"])==set(seal["answer_keys"])) or
              (row["decision"] in ("UNKNOWN","ERROR") and row["answer"] is None
               and isinstance(row["reason"],str) and row["reason"]),"decision contract")
        rows.append(row)
        logs.append(dict(out["audit"],process_seconds=time.perf_counter()-start,
                         worker_exited=True,reads=files,result_sha256=digest(row)))
    check(logs[1]["raw_sha256"]==logs[2]["raw_sha256"],"different evidence")
    return rows,logs


def reload_run(folder,pin):
    """Validate the contiguous journal. Never pass prediction records into snapshot replay."""
    parent=pin
    docs,units,all_files={},{},{}
    latest=None
    disclosed=[]
    count=0
    while True:
        step=folder/f"{count:06}"
        if not step.exists():
            break
        check(step.resolve()==step,"stage path")
        record=read(step/"receipt.json")
        check(record["parent"]==parent and record["index"]==count,"chain")
        for name,h in record["files"].items():
            check(Path(name).name==name and hashed(step/name)==h,"artifact substitution")
            all_files[f"{count:06}/{name}"]=h
        parent=hashed(step/"receipt.json")
        all_files[f"{count:06}/receipt.json"]=parent
        op=record["action"]
        if op in ("init","event"):
            check((count==0)==(op=="init"),"unexpected initialization")
            if op=="event":
                check(record["files"]["record.json"]==record["input_sha256"],"event source")
                disclosed.append(parse(exact(step/"record.json",record["input_sha256"])))
                check(digest(disclosed)==record["evidence_sha256"],"changed disclosure order")
            for m in MODES:
                check(record["files"][m+".json"]==sha(canonical(snapshot(m,disclosed))+b"\n"),
                      "unexpected snapshot content")
            latest=(step,record)
        elif op=="register":
            check(record["input_sha256"]==record["files"]["document.xlsx"] and
                  record["case"] not in docs,"registration drift")
            docs[record["case"]]=(step/"document.xlsx",record["files"]["document.xlsx"])
        elif op=="predict":
            check(record["id"] not in units and record["case"] in docs,"identity drift")
            units[record["id"]]=step
        else:
            raise ValueError("operation")
        count+=1
    check(latest is not None,"missing init")
    step,record=latest
    memory={m:parse(exact(step/(m+".json"),record["files"][m+".json"])) for m in MODES}
    check(disclosed==memory["E1"]["raw"]==memory["E2"]["raw"],"history mismatch")
    return count,parent,docs,units,memory,all_files


def commit(folder,index,parent,action,objects,**detail):
    target=folder/f"{index:06}"
    check(not target.exists(),"stage occupied")
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        stage=Path(tmp)/"new"
        stage.mkdir()
        pins={}
        for name,obj in objects.items():
            data=obj if type(obj) is bytes else canonical(obj)+b"\n"
            with (stage/name).open("xb") as f:
                f.write(data)
            pins[name]=sha(data)
        h=store(stage/"receipt.json",dict(FLAGS,parent=parent,index=index,action=action,files=pins,**detail))
        stage.rename(target)
    return h


def ingest(a,extension):
    check(re.fullmatch(r"[a-zA-Z0-9_-]{1,96}\."+extension,a.input),"basename only")
    return exact(ROOT/"eval_r1_input"/a.run/a.input,a.sha256)


def run(a,pin,seal,folder):
    op=a.op
    if op=="init":
        check(not any(folder.glob("[0-9]*")),"existing run")
        head=commit(folder,0,pin,op,{m+".json":snapshot(m,[]) for m in MODES},memory_writes=list(MODES))
        return dict(FLAGS,head=head)
    count,parent,docs,units,memory,files=reload_run(folder,pin)
    final=folder/"prediction_seal.json"
    if op=="verify":
        receipt=parse(exact(final,a.seal_sha256)) if a.seal_sha256 else read(final)
        check(receipt["journal"]==files and receipt["parent"]==parent and receipt["program"]==pin,"final chain")
        for name in ["predictions.json","audit.json"]:
            exact(folder/name,receipt["files"][name])
        check(receipt["rows"]==3*len(units),"row count")
        return dict(FLAGS,verified=True,seal=hashed(final),rows=receipt["rows"])
    check(not final.exists(),"closed")
    if op in ("snapshot","restore"):
        if op=="restore":
            check(a.head==parent,"stale snapshot")
        return dict(FLAGS,head=parent,versions={m:digest(memory[m]) for m in MODES})
    if op=="register":
        key=identity(a.case)
        check(key.casefold() not in {k.casefold() for k in docs},"existing document")
        data=ingest(a,"xlsx")
        check(len(data)<=8_000_000,"size")
        head=commit(folder,count,parent,op,{"document.xlsx":data},case=key,input_sha256=a.sha256)
    elif op=="event":
        raw=ingest(a,"json")
        event=parse(raw)
        prefix=memory["E1"]["raw"]+[event]
        new={m+".json":snapshot(m,prefix) for m in MODES}
        check(memory["E0"]==new["E0.json"],"reset drift")
        head=commit(folder,count,parent,op,dict(new,**{"record.json":raw}),input_sha256=a.sha256,
                    memory_writes=["E1","E2"],evidence_sha256=digest(prefix))
    elif op=="predict":
        uid=identity(a.id)
        identity(a.session)
        check(uid not in units and a.case in docs,"unit or registration")
        data=exact(*docs[a.case])
        rows,logs=predict(memory,data,a.case,uid,a.session,seal)
        check(program()==seal,"dependency drift")
        commit(folder,count,parent,op,{"rows.json":rows,"audit.json":logs},
               id=uid,case=a.case,session=a.session,memory_writes=[])
        return rows
    elif op=="finish":
        check(units and not (folder/"predictions.json").exists() and not (folder/"audit.json").exists(),"unfinished")
        rows,logs=[],[]
        for step in units.values():
            for name,target in [("rows.json",rows),("audit.json",logs)]:
                target.extend(parse(exact(step/name,files[f"{step.name}/{name}"])))
        check(len(rows)==len(logs)==3*len(units) and len({(r["id"],r["mode"]) for r in rows})==len(rows),
              "incomplete matrix")
        pins={"predictions.json":store(folder/"predictions.json",rows),
              "audit.json":store(folder/"audit.json",dict(FLAGS,rows=logs,external_requests=0,inferences=0))}
        h=store(final,dict(FLAGS,protocol=PROTOCOL,program=pin,parent=parent,rows=len(rows),
                           files=pins,journal=files,workers_exited=True))
        return dict(FLAGS,files=pins,rows=len(rows),seal=h)
    else:
        raise ValueError("operation")
    return dict(FLAGS,head=head)


def main():
    check(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.flags.utf8_mode,
          "require -I -S -B -X utf8")
    parser=argparse.ArgumentParser(allow_abbrev=False)
    sub=parser.add_subparsers(dest="op",required=True)
    sub.add_parser("seal")
    for action,opts in {"verify-program":[],"init":[],"register":["case","input","sha256"],
                        "event":["input","sha256"],"predict":["case","session","id"],"snapshot":[],
                        "restore":["head"],"finish":[],"verify":[]}.items():
        cmd=sub.add_parser(action,allow_abbrev=False)
        cmd.add_argument("--program-sha256",required=True)
        if action!="verify-program":
            cmd.add_argument("--run",required=True)
        if action=="verify":
            cmd.add_argument("--seal-sha256")
        for name in opts:
            cmd.add_argument("--"+name,required=True)
    a=parser.parse_args()
    path=OUT/"program_seal.json"
    check(OUT.resolve()==OUT,"output directory")
    seal=program()
    if a.op=="seal":
        OUT.mkdir(parents=True,exist_ok=True)
        return dict(FLAGS,sha256=store(path,seal))
    pin=a.program_sha256
    check(parse(exact(path,pin))==seal,"program changed")
    if a.op=="verify-program":
        return dict(FLAGS,verified=True,sha256=pin)
    check(re.fullmatch("[a-zA-Z0-9_-]{1,64}",a.run),"run")
    folder=OUT/a.run
    check(folder.resolve()==folder,"run redirection")
    if a.op=="init":
        folder.mkdir()
    lock=folder/".busy"
    with lock.open("xb"):
        pass
    try:
        return run(a,pin,seal,folder)
    finally:
        lock.unlink()


if __name__=="__main__":
    try:
        sys.stdout.buffer.write(canonical(main())+b"\n")
    except Exception as exc:
        print("R1 stopped",type(exc).__name__,file=sys.stderr)
        sys.exit(1)
