"""DM-4D-1.0 S0. Standalone verifier and sealed scoring process. Standard library only."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parent
RUN=ROOT/"results"/"v04d"/"run01"
FIT="873264901b01efe15b21a97c4cad628597043951973e0150d7afdc8ea2bfa023"
PREDICTOR="372905a42b48a7785e50e70faabc94fa11504085ca69936abdb3b28f19dee7d7"
PROGRAM="s0_program_seal.json"
MODULES=("score_4d.py","s0_4d_excel.py","s0_4d_judge.py","s0_4d_metrics.py")
TEST="tests/test_s0_4d.py"
DOC="README_s0_4d.md"
FLAGS=dict(synthetic=True,shadow=True,can_decide=False,can_publish=False)
POLICIES="HKUCD"
STAGES=["V"+str(i) for i in range(6)]
ARGS=["-I","-S","-B","-X","utf8"]
THEME={"subject":"Via","item":"CD"}


def guard(value,reason):
    if not value:
        raise ValueError(reason)


def pack(obj):
    return json.dumps(obj,ensure_ascii=False,sort_keys=True,allow_nan=False,separators=(",",":")).encode()


def decode(raw):
    def unique(pairs):
        obj=dict(pairs)
        guard(len(obj)==len(pairs),"duplicate JSON field")
        return obj
    obj=json.loads(raw.decode("utf8"),object_pairs_hook=unique)
    pack(obj)
    return obj


def fingerprint(raw):
    return hashlib.sha256(raw).hexdigest()


def load(path):
    guard(path.resolve()==path.absolute() and path.is_file() and path.stat().st_nlink==1,"unsafe path")
    return path.read_bytes()


def pinned(path,expected):
    raw=load(path)
    guard(fingerprint(raw)==expected,"input changed")
    return raw


def write_new(path,obj):
    guard(path.parent.resolve()==path.parent.absolute() and not path.exists(),"output exists or unsafe")
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        p=Path(tmp)/"new"
        raw=pack(obj)+b"\n"
        p.write_bytes(raw)
        if os.name=="nt":
            p.rename(path)
        else:
            os.link(p,path)
    pin=fingerprint(raw)
    pinned(path,pin)
    return pin


def protected(assets=False):
    fit=decode(pinned(RUN/"fit_seal.json",FIT))
    pinned(RUN/"prediction_code.json",PREDICTOR)
    guard(fit["files"]["prediction_code.json"]==PREDICTOR and fit["fit_sealed"]
          and fit["replay_workers_exited"] and fit["policies"]==list(POLICIES),"fit contract")
    for directory,keys in ((RUN,fit["files"]),(ROOT,fit["code"])):
        for key,h in keys.items():
            pinned(directory/key,h)
    if assets:
        archive=decode(pinned(RUN/"original.json",fit["files"]["original.json"]))
        for k,(size,h) in archive["files"].items():
            guard(len(pinned(ROOT/k,h))==size,"protected size")
    return fit


def contracts():
    return dict(manifest="sealed prediction bundle with byte hashes for predictions.json, cases.json, mapping.json and listed simple .xlsx names",
                labels="separately pinned UTF-8 lines: case_id primary alternate",
                labels_allowed=["1-based logical candidate","multi","missing","conflict","stale"],
                fit_inputs=["protocol.json",*[s+".json" for s in STAGES]],
                outer_hash_only=["fit_seal.json","prediction_code.json","fit files and code","protected ledger"],
                worker_inputs=["job.json",*MODULES],stages=STAGES,policies=list(POLICIES),
                descriptor=["meta","measurements","file"],measurement=["mark","lot","revision","value","unit"],
                mapping="case_id to ordered sheet-qualified measurement cells",theme=THEME)


def sources():
    return {k:fingerprint(load(ROOT/k)) for k in (*MODULES,TEST,DOC)}


def program(tests):
    return dict(FLAGS,stage="S0",protocol="DM-4D-1.0",parent=FIT,prediction_code=PREDICTOR,
                dependencies=sources(),runtime=sys.version.split()[0],flags=ARGS,standard_library_only=True,
                contract=contracts(),conditions=DOC,tests=tests,scoring_executed=False,
                transfer_received=False,labels_received=False,external_requests=0)


def specification(fit):
    def artifact(name):
        return decode(pinned(RUN/name,fit["files"][name]))
    p=artifact("protocol.json")
    seed=p["initial"]
    spec=dict(fixed=p["fixed"],domain=p["domain"],initial_rules=seed["rules"],
              initial_limits=seed["limits"],theme=THEME)
    history={}
    previous=[]
    for stage in STAGES:
        snapshot=artifact(stage+".json")
        events=snapshot["events"]
        guard(fingerprint(pack(snapshot))==fit["snapshots"][stage] and snapshot["stage"]==stage
              and len(events)==int(stage[1:]) and events[:len(previous)]==previous,"event history mismatch")
        history[stage]=events
        previous=events
    return spec,history


def read_bundle(args,fit_hash):
    """Validate the frozen predictions and sources before accepting separate labels."""
    manifest=Path(args.manifest).absolute()
    bundle=decode(pinned(manifest,args.manifest_sha256))
    keys=set(FLAGS)|{"fit_sha256","program_sha256","prediction_exited","files"}
    guard(set(bundle)==keys and all(bundle[k] is v for k,v in FLAGS.items()) and
          bundle["fit_sha256"]==fit_hash and bundle["program_sha256"]==args.program_sha256 and
          bundle["prediction_exited"] is True,"unsealed prediction")
    pins=bundle["files"]
    def take(name):
        guard(re.fullmatch(r"[A-Za-z0-9_-]+\.(json|xlsx)",name),"bundle path")
        return pinned(manifest.parent/name,pins[name])
    cases=decode(take("cases.json"))
    filenames=[c["file"] for c in cases]
    guard(len(set(x.lower() for x in filenames))==len(filenames) and
          all(x.endswith(".xlsx") for x in filenames) and
          set(pins)=={"cases.json","mapping.json","predictions.json",*filenames},"extra or missing artifact")
    books={k:base64.b64encode(take(k)).decode("ascii") for k in filenames}
    raw=take("predictions.json")
    mapping=decode(take("mapping.json"))
    return cases,books,mapping,raw


def formal_job(args,fit):
    """Only reachable from explicit scoring or score replay, never during preparation."""
    cases,books,mapping,raw=read_bundle(args,FIT)
    spec,history=specification(fit)
    labels=pinned(Path(args.labels).absolute(),args.labels_sha256)
    return dict(spec=spec,events=history,snapshots=fit["snapshots"],cases=cases,books=books,
                mapping=mapping,predictions=base64.b64encode(raw).decode("ascii"),
                prediction_sha256=fingerprint(raw),labels=base64.b64encode(labels).decode("ascii"))


def evaluate(job):
    from s0_4d_excel import BrokenWorkbook, inspect_xlsx
    from s0_4d_judge import assess, check_worlds, evidence_at, index_rows, parse_labels
    from s0_4d_metrics import summarize
    spec=job["spec"]
    cases=job["cases"]
    raw=base64.b64decode(job["predictions"],validate=True)
    guard(fingerprint(raw)==job["prediction_sha256"],"predictions changed")
    rows=decode(raw)
    guard(set(rows)=={"rows"} and type(rows["rows"]) is list,"predictions envelope")
    stages=sorted(job["snapshots"])
    guard(stages and stages==sorted(job["events"]),"history coverage")
    states={v:evidence_at(spec,job["events"][v]) for v in stages}
    books={}
    pins={}
    used=set()
    for desc in cases:
        guard(set(desc)=={"meta","measurements","file"},"case descriptor")
        name=desc["file"]
        cid=desc["meta"]["case_id"]
        guard(isinstance(cid,str) and re.fullmatch(r"\S+",cid) and cid not in pins and name not in used,
              "case identity")
        used.add(name)
        data=base64.b64decode(job["books"][name],validate=True)
        pins[cid]=fingerprint(data)
        try:
            books[cid]=inspect_xlsx(data,desc,job["mapping"][cid],spec["theme"])
        except BrokenWorkbook:
            books[cid]=None
    guard(used==set(job["books"]) and pins.keys()==job["mapping"].keys(),"case set mismatch")
    indexed=index_rows(rows["rows"],pins,job["snapshots"],POLICIES)
    labels=parse_labels(base64.b64decode(job["labels"],validate=True))
    guard(labels.keys()==pins.keys(),"label set mismatch")
    for cid,b in books.items():
        if b is not None:
            check_worlds(b,labels[cid],states.values())
    worlds={}
    for i,world in enumerate(("primary","alternate")):
        matrix={v:{p:{cid:assess(indexed[v,p,cid],b,states[v],labels[cid][i])
                       for cid,b in books.items()} for p in POLICIES} for v in stages}
        worlds[world]=dict(prediction_sha256=fingerprint(raw),**summarize(matrix))
    guard(pack(rows)==pack(decode(raw)),"mutated prediction")
    return dict(FLAGS,worlds=worlds,unique_inputs=len(pins),predictions=len(indexed),
                sources=pins,broken=[k for k,v in books.items() if v is None],
                event_prefixes={v:fingerprint(pack(job["events"][v])) for v in stages})


def worker():
    allowed=set(MODULES)|{"job.json"}
    guard({p.name for p in ROOT.iterdir()}==allowed,"worker staging")
    opened=set()
    def restrict(kind,args):
        if kind.startswith(("socket.","subprocess.","sqlite3.","os.system","os.spawn","os.exec")):
            raise PermissionError("blocked operation")
        if kind=="open" and not isinstance(args[0],int):
            path=Path(os.fsdecode(args[0])).absolute()
            if path.suffix==".pyc" and not path.exists():
                return
            if path.is_relative_to(Path(sys.base_prefix)/"Lib") and "site-packages" not in path.parts:
                return
            guard(path.parent==ROOT and path.name in allowed and not args[2] &
                  (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC),"blocked file")
            opened.add(path.name)
    sys.addaudithook(restrict)
    sys.path.insert(0,str(ROOT))
    data=load(ROOT/"job.json")
    result=evaluate(decode(data))
    guard(opened==allowed-{"score_4d.py"},"unexpected reads")
    sys.stdout.buffer.write(pack(dict(input_hash=fingerprint(data),result=result,reads=sorted(opened))))


def isolated(job=None):
    testing=job is None
    names=(*MODULES,TEST) if testing else MODULES
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        w=Path(tmp)
        hashes={}
        for name in names:
            data=load(ROOT/name)
            dest=w/Path(name).name
            dest.write_bytes(data)
            hashes[name]=fingerprint(data)
            pinned(dest,hashes[name])
        if not testing:
            payload=pack(job)
            (w/"job.json").write_bytes(payload)
        env={k:v for k,v in os.environ.items() if k.upper() in ("SYSTEMROOT","WINDIR")}
        env.update(TEMP=tmp,TMP=tmp,TMPDIR=tmp,HOME=tmp,USERPROFILE=tmp)
        proc=subprocess.run([sys.executable,*ARGS,"score_4d.py","--unit" if testing else "--worker"],
            cwd=w,env=env,stdin=subprocess.DEVNULL,capture_output=True,timeout=180)
        if testing and proc.stderr:
            print(proc.stderr.decode("utf8","replace")[-2000:],file=sys.stderr)
        guard(proc.returncode==0 and not proc.stderr,"isolated validation failed")
        for name,h in hashes.items():
            pinned(ROOT/name,h)
            pinned(w/Path(name).name,h)
        response=decode(proc.stdout)
        if not testing:
            guard(response["input_hash"]==fingerprint(payload),"job mismatch")
        return response


def unit():
    import unittest
    sys.path.insert(0,str(ROOT))
    suite=unittest.defaultTestLoader.loadTestsFromName("test_s0_4d")
    run=unittest.TestResult()
    suite.run(run)
    if not run.wasSuccessful() or run.skipped or not run.testsRun:
        for _,detail in run.failures+run.errors:
            print(detail,file=sys.stderr)
        raise ValueError("fixture tests")
    sys.stdout.buffer.write(pack(dict(count=run.testsRun,failed=0,skipped=0,fixture="ceramic",isolated=True)))


def main():
    parser=argparse.ArgumentParser()
    modes=parser.add_mutually_exclusive_group(required=True)
    for name in ("test","prepare","verify-program","score","verify","unit","worker"):
        modes.add_argument("--"+name,action="store_true")
    for name in ("manifest","manifest-sha256","labels","labels-sha256","program-sha256","output"):
        parser.add_argument("--"+name)
    a=parser.parse_args()
    guard(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.flags.utf8_mode,
          "use -I -S -B -X utf8")
    if a.unit:
        return unit()
    if a.worker:
        return worker()
    if a.test:
        print(isolated())
        return
    guard(not any([a.manifest,a.manifest_sha256,a.labels,a.labels_sha256,a.output]) or a.score or a.verify,
          "no evaluation inputs during preparation")
    before=sources()
    fit=protected()
    tests=isolated()
    guard(tests["count"]==21 and not tests["failed"] and not tests["skipped"],"test coverage drift")
    seal=program(tests)
    guard(before==seal["dependencies"] and protected()==fit,"preparation drift")
    if a.prepare:
        print("sealed",write_new(RUN/PROGRAM,seal))
        return
    guard(pack(seal)+b"\n"==pinned(RUN/PROGRAM,a.program_sha256),"program drift")
    if a.verify_program:
        print("verified",a.program_sha256,"tests",tests["count"])
        return
    guard(all([a.manifest,a.manifest_sha256,a.labels,a.labels_sha256,a.output]),"missing score inputs")
    out=Path(a.output).absolute()
    guard(out.parent==RUN and re.fullmatch(r"scores[_a-z0-9-]*\.json",out.name),"result path")
    protected(assets=True)
    job=formal_job(a,fit)
    guard(sorted(job["snapshots"])==STAGES and job["spec"]["theme"]==THEME,"formal contract")
    response=isolated(job)
    guard(response==isolated(job) and job==formal_job(a,fit) and protected(assets=True)==fit
          and program(tests)==seal,"replay or input drift")
    pinned(RUN/PROGRAM,a.program_sha256)
    record=dict(FLAGS,program=a.program_sha256,fit=FIT,manifest=a.manifest_sha256,
                labels_sha256=a.labels_sha256,**response)
    if a.score:
        print("scored",write_new(out,record))
    else:
        print("verified",fingerprint(pinned(out,fingerprint(pack(record)+b"\n"))))


if __name__=="__main__":
    main()
