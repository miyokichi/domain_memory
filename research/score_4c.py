"""S0 controller. Only the independent worker may decode the two scoring files."""
import argparse
from hashlib import sha256
from pathlib import Path
import os,re,stat,subprocess,sys,tempfile
ROOT=Path(__file__).resolve().parent
if sys.flags.isolated:sys.path.insert(0,str(ROOT))
from phase4_io import FLAGS,canonical,check,digest,hashed,location,parse,read,reduced_env,store,verify

W=location("v04c","run01")
PRED="c1750e989d39d47ff7c833d6f619c6f594d9ec6d3dc20fa65b76261dd8a75c41"
FIT="bc88219cf4dea5c88b52bc007f9a9e63a90507a43e9ad9d9c8cefc7e6ea6a67b"
MODULES=("phase4_io.py","audit_space.py","report_representation.py","s0_metrics.py","s0_integrity.py","s0_runner.py")
CODE=(*MODULES,"score_4c.py","tests/test_s0.py","phase4_guard.py")
PROGRAM="s0_program_seal.json"
RESULTS=("scores.json","audit.json","comparison.md","gate.json")


def program():
    body=dict(FLAGS,stage="S0",parent=PRED,fit=FIT,python=sys.version.split()[0],
              code={k:hashed(ROOT/k) for k in CODE},isolated_modules=list(MODULES),
              scoring_files=["labels.json","anchors.json"],score_executed=False)
    return dict(body,digest=digest(body))


def launch(job,paths,pins,mode):
    check(mode in ("mock","official") and len(paths)==len(pins)==2 and
          all(re.fullmatch("[a-f0-9]{64}",h) for h in pins),"two SHA-256 pins required")
    with tempfile.TemporaryDirectory(dir=ROOT) as t:
        temp=Path(t)
        for k in MODULES:
            with (temp/k).open("xb") as f:f.write((ROOT/k).read_bytes())
            check(hashed(temp/k)==hashed(ROOT/k),"module drift")
        data=temp/"source.json"
        h=store(data,job)
        check({x.name for x in temp.iterdir()}=={*MODULES,data.name},"worker staging")
        r=subprocess.run([sys.executable,"-I","-S","-B","-X","utf8","s0_runner.py",mode,
                          str(data),*map(str,paths),h,*pins],cwd=temp,env=reduced_env(temp),
                         stdin=subprocess.DEVNULL,capture_output=True,timeout=300)
        check(r.returncode==0 and not r.stderr,"scoring worker failed")
        out=parse(r.stdout)
        check(out.get("status")!="error",out.get("reason","worker error"))
        check(out["reads"]==["source","labels","anchors"] and
              out["hashes"]==dict(source=h,labels=pins[0],anchors=pins[1]) and
              out["fixture"]==(mode=="mock"),"worker audit")
        return out


def frozen():
    check(hashed(W/"prediction_seal.json")==PRED and hashed(W/"fit_seal.json")==FIT,"wrong parent")
    p=verify(W,"prediction_seal.json")
    f=verify(W,"fit_seal.json")
    for obj in (p,f):
        check(obj["digest"]==digest({k:v for k,v in obj.items() if k!="digest"}),"digest")
    check(p["worker_exited"] and p["prediction_sealed"] and not p["scored"] and p["parent"]==FIT
          and p["rows"]==162 and p["snapshots"]==27 and f["fit_sealed"] and f["search_exited"],"seal")
    check(all(hashed(W/k)==h for k,h in f["previous_files"].items()),"fit dependencies")
    audit=read(W/"t1_audit.json")
    check(audit["reads"]==["basis","input"] and audit["external_requests"]==0 and audit["worker_exited"]
          and audit["inputs"]==6 and audit["rows"]==162 and audit["overlaps"]==0 and
          audit["input_sha256"]==p["input_sha256"] and audit["output_sha256"]==p["files"]["predictions.json"]
          and audit["program_sha256"]==p["program_sha256"]==hashed(W/"t1_program_seal_v2.json"),"T1 isolation")
    v2=read(W/"t1_program_seal_v2.json")
    v1=read(W/"t1_program_seal.json")
    check(v2["previous_program_sha256"]==hashed(W/"t1_program_seal.json") and
          v2["basis"]==v1["basis"] and v2["parent"]==FIT,"T1 program lineage")
    for code in (v1["code"],v2["code"],read(W/"manifest.json")["code"],
                 *(read(W/(k+".json"))["source"]["code"] for k in ("r1_initial_audit","r2_audit","r3_audit"))):
        check(all(hashed(ROOT/k)==h for k,h in code.items()),"sealed code changed")
    check(all(hashed(ROOT/"v04c_start/inputs"/(k+".json"))==h for k,h in read(W/"manifest.json")["public"].items()),
          "public input changed")
    for event,h in [("teaching",read(W/"r1_seal.json")["event"]),("c01",read(W/"r2_seal.json")["event"]),("c02",f["event"])]:
        check(hashed(ROOT/"v04c_start/events"/(event+".json"))==h,"event changed")
    pre=read(W/"precheck.json")
    check(pre["tests"]==358 and pre["copy_matches"] and all(x["exit"]==0 for x in pre["log"])
          and pre["original"]==hashed(W/"original.json"),"C01 precheck")
    replay=read(W/"fit_replay.json")
    check(replay["identical"] and replay["exited"]==2 and
          all(f["files"][k]==h for k,h in replay["hashes"].items()),"fit replay")
    for phase,run,key in (("v04a","run02","4A"),("v04b","run01","4B")):
        g=location(phase,run)/"gate.json"
        check(hashed(g)==read(W/"manifest.json")["parent"]["gates"][key] and read(g)["pass"],"C01 gate")
    return p


def preserved():
    ledger=read(W/"original.json")
    for k,(size,h) in ledger["files"].items():
        f=ROOT/k
        check(f.stat().st_size==size and hashed(f)==h,"previous artifact drift")
    for opts,h in zip(([],["--cached"]),ledger["diff"],strict=True):
        raw=subprocess.check_output(["git","--no-optional-locks","diff",*opts,"--no-ext-diff"],cwd=ROOT)
        check(sha256(raw).hexdigest()==h,"tracked changes")
    return len(ledger["files"])


def archive():
    names=("history","withdrawals","manifest","pools","diagnostic","r1_initial_audit",
           "before_c01","after_c01","before_c02","after_c02","r1_audit","r2_audit","r3_audit")
    data=dict(archive={k:read(W/(k+".json")) for k in names})
    for k in ("teaching","c01","c02"):
        data[k]=read(ROOT/"v04c_start/events"/(k+".json"))
    for k,file in (("probe","diagnostic"),("questions","questions")):
        data[k]=read(ROOT/"v04c_start/inputs"/(file+".json"))
    return data


def formal_job():
    p=frozen()
    job=archive()
    job.update(predictions=read(W/"predictions.json"),prediction_hash=p["files"]["predictions.json"],
               legacy_cards=read(ROOT/"v04ab_start/final/cards.json"),
               legacy_gold=read(ROOT/"v04ab_start/scoring/4b.json"))
    check(job["predictions"]["input_sha256"]==p["input_sha256"] and job["predictions"]["fit"]==FIT
          and job["predictions"]["basis_sha256"]==read(W/"t1_audit.json")["basis_sha256"],"frozen projection")
    return job


def scoring_path(arg,filename):
    expected=Path("v04c_start")/"scoring"/filename
    check(Path(arg) in (expected,ROOT/expected),"designated scoring path only")
    p=ROOT
    for component in expected.parts:
        p=p/component
        info=p.lstat()
        check(not stat.S_ISLNK(info.st_mode) and not getattr(info,"st_file_attributes",0)&1024,"linked path")
    check(p.resolve()==p and stat.S_ISREG(info.st_mode) and info.st_nlink==1,"unsafe scoring path")
    return p


def regression():
    # Separate legacy process. The original 358-test suite only. No T1 or scoring files.
    code="""from phase4_guard import regression
from phase4_io import read,location
a=location('v04a','run02')
b=location('v04b','run01')
extra=(*read(a/'gate.json')['code'],*read(b/'gate.json')['code'],
       'v04ab_start/inputs/common/confirmations.json','v04ab_start/inputs/4a/cases.json',
       'v04ab_start/inputs/4a/legacy.json','v04ab_start/inputs/4a/events.json',
       'v04ab_start/inputs/4b/search.json','v04ab_start/inputs/4b/questions.json')
result=regression(a,extra,full=False)
if result['tests']!=358 or result['skipped']:raise ValueError('regression')
"""
    r=subprocess.run([sys.executable,"-B","-X","utf8","-c",code],cwd=ROOT,
                     stdin=subprocess.DEVNULL,capture_output=True,timeout=300)
    check(r.returncode==0,"separate legacy regression failed")


def formal(paths,pins,again):
    program_hash=hashed(W/PROGRAM)
    check(read(W/PROGRAM)==program(),"program changed")
    if again:
        g=verify(W,"gate.json")
        check(g["pass"] and g["parent"]==PRED and g["program"]==program_hash and g["pins"]==pins,"gate")
    else:
        check(not any((W/k).exists() for k in (*RESULTS,"scoring_error.json")),"already reserved")
    frozen()
    count=preserved()
    job=formal_job()
    result=launch(job,paths,pins,"official")
    if not again:
        check(result==launch(formal_job(),paths,pins,"official"),"independent process replay")
        regression()
    check(frozen()["files"]["predictions.json"]==job["prediction_hash"] and count==preserved()
          and read(W/PROGRAM)==program() and hashed(W/PROGRAM)==program_hash,"source drift")
    result["checks"]["C15"]="isolated replay, 358 archived tests and preservation"
    check(set(result["checks"])=={f"C{i:02}" for i in range(1,16)},"acceptance incomplete")
    report=result.pop("report").encode("utf8")
    table=result.pop("metrics")
    scores=dict(FLAGS,conditions=table,unique_inputs=6,rows=162,parent=PRED)
    audit=dict(result,protected=count,legacy_tests=358,isolated_replay=True,program=program_hash)
    contents={"scores.json":canonical(scores)+b"\n","audit.json":canonical(audit)+b"\n","comparison.md":report}
    gate=dict(FLAGS,parent=PRED,program=program_hash,pins=pins,
              files={k:sha256(raw).hexdigest() for k,raw in contents.items()},checks=result["checks"])
    gate["pass"]=True
    contents["gate.json"]=canonical(dict(gate,digest=digest(gate)))+b"\n"
    if again:
        check(all((W/k).read_bytes()==v for k,v in contents.items()),"rescore mismatch")
    else:
        with tempfile.TemporaryDirectory(dir=W) as t:
            for k,raw in contents.items():
                with (Path(t)/k).open("xb") as stream:stream.write(raw)
            verify(Path(t),"gate.json")
            check(not any((W/k).exists() for k in contents),"output collision")
            for k in contents:(Path(t)/k).rename(W/k)
    print("verified" if again else "sealed",hashed(W/"gate.json"))


def main():
    ap=argparse.ArgumentParser()
    group=ap.add_mutually_exclusive_group(required=True)
    for flag in ("prepare","verify-program","score","verify"):
        group.add_argument("--"+flag,action="store_true")
    for flag in ("labels","anchors","labels-sha256","anchors-sha256","program-sha256"):
        ap.add_argument("--"+flag)
    a=ap.parse_args()
    frozen()
    if a.prepare:
        check(not any((W/k).exists() for k in RESULTS),"existing score")
        store(W/PROGRAM,program())
    check(read(W/PROGRAM)==program(),"version mismatch")
    if a.prepare or a.verify_program:
        print("S0 program",hashed(W/PROGRAM),"prediction",PRED)
        return
    check(a.program_sha256==hashed(W/PROGRAM),"program SHA")
    paths=[scoring_path(a.labels,"labels.json"),scoring_path(a.anchors,"anchors.json")]
    pins=[a.labels_sha256,a.anchors_sha256]
    check(all(isinstance(h,str) and re.fullmatch("[0-9a-f]{64}",h) for h in pins),"pins")
    try:formal(paths,pins,a.verify)
    except Exception as exc:
        if a.score and not (W/"gate.json").exists() and not (W/"scoring_error.json").exists():
            store(W/"scoring_error.json",dict(FLAGS,parent=PRED,status="error",score=None,reason=str(exc)[:120]))
        raise


if __name__=="__main__":
    main()
