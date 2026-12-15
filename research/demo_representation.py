"""Phase 4C I0/I1 only. Freeze the public protocol. No release files are searched."""
import argparse
import subprocess
import sys
from hashlib import sha256

from phase4_io import (ROOT,KIT,FLAGS,check,fields,digest,read,store,hashed,location,verify,
                       isolated,canonical)
from representation_space import config
from review_phase4a import validate

PUBLIC=ROOT/"v04c_start"/"inputs"
PINS={
    "protocol": "808a3414406aa8f1444b056159ccb43229ba6c85b1ce1510d09267ab4d4bd328",
    "diagnostic": "d569c6c81311aa43edafd5e6d60abcfef42727600d0129229cb785b45681e4f2",
    "questions": "3f168d012ccefbcec1e12cc3c9cb3b8324223701fcea570969647e70f8a92e7d"
}
PARENTS={"4A":"276dfb5d873c42303f6982fa800c13517abe6ec506b414f2bec6d4436645d50e",
         "4B":"727e6ca89a3730b06413f1d6f46a1f29a0f3c6c7279af5cbcfa4730a4fb06077"}
ORIGINAL="c6565ae1b97b23d066b3f6b47aeeab0b4e5eaa0d98d717d41a1b4c75505216c8"
WORK=("rule_space.py","question_plan.py","representation_space.py","representation_trial.py")
CODE=(*WORK,"phase4_io.py","phase4_guard.py","review_phase4a.py","audit_space.py",
      "demo_representation.py","report_representation.py","tests/test_representation.py")


def signatures():
    actual={k:hashed(PUBLIC/(k+".json")) for k in PINS}
    check(actual==PINS,"public bytes changed")
    return actual


def public_inputs():
    signatures()
    data={k:read(PUBLIC/(k+".json")) for k in PINS}
    check(all(sha256((PUBLIC/(k+".json")).read_bytes()).hexdigest()==h for k,h in PINS.items()),"public drift")
    check(data["protocol"]["order_of_release"]==[q["id"] for q in data["questions"]["items"]],"probe order")
    return data


def parents():
    a=location("v04a","run02")
    b=location("v04b","run01")
    check(validate(a)==PARENTS["4A"] and hashed(b/"gate.json")==PARENTS["4B"],"parent gate")
    g=read(b/"gate.json")
    check(g["phase"]=="4B" and g["run"]==b.name and g["pass"] and all(g["tests"].values())
          and len(g["tests"])==14 and digest({k:v for k,v in g.items() if k!="digest"})==g["digest"],"4B")
    check(all(hashed(b/k)==v for k,v in g["files"].items())
          and all(hashed(ROOT/k)==v for k,v in g["code"].items()),"4B drift")
    check(read(b/"manifest.json")["gate"]==g["parent"]==PARENTS["4A"],"4A link")
    seal=verify(b,"pool_seal.json")
    check(all(hashed(b/k)==v for k,v in seal["fixed"].items()),"question seals")
    check(verify(b,"prediction_seal.json")["parent"]==hashed(b/"pool_seal.json"),"prediction seal")
    return dict(gates=PARENTS,history=hashed(b/"histories.json"),pool_seal=hashed(b/"pool_seal.json"),
                prediction_seal=hashed(b/"prediction_seal.json"),recovery_seal=hashed(a/"seal.json"))


def initial(protocol):
    """Read archived responses first. The responder table is a cross-check only."""
    b=location("v04b","run01")
    hist=read(b/"histories.json")["items"]
    old=read(KIT/"inputs/common/confirmations.json")
    questions=read(KIT/"inputs/4b/questions.json")["items"]
    check(questions==read(b/"questions.json")["items"] and old["synthetic"] is True,"old questions")
    byid={r["id"]:r["methods"] for r in questions}
    check(len(byid)==len(questions)==4,"old probes")
    projected={}
    for p in sorted({t["purpose"] for t in protocol["tracks"]}):
        facts={r["id"].removeprefix(p+"-"):r for r in old["purposes"][p]}
        check(len(facts)==len(old["purposes"][p])==12,"initial rows")
        branch=hist[p+"/split/4"]
        check(len(branch)==5 and branch[-1]["before"]["facts"]==16 and
              branch[-1]["before"]["stop"]=="exhausted","missing history")
        parent=None
        for i,item in enumerate(branch):
            s=item["before"]
            check(s["branch"]==[p,"split",4] and s["parent"]==parent and s["cost"]==i,"branch chain")
            parent=s["snapshot_id"]
            if i==4:break
            r=item["reply"]
            fields(r,"purpose qid answer ref")
            q=r["qid"]
            check(q==s["selected"] and q in byid and q not in facts and r["purpose"]==p and
                  r["answer"] in ("include","exclude") and r["ref"] and
                  digest(r)==item["responder"]["output_hash"],"archived reply")
            facts[q]=dict(id=p+"-"+q,methods=byid[q],answer=r["answer"],ref=r["ref"])
        check(set(facts)==set(protocol["old_evidence"]),"missing old confirmation")
        projected[p]=dict(scope=dict(old["scope"],purpose=p),facts=[facts[k] for k in protocol["old_evidence"]])
    table=read(KIT/"responder/answers.json")["answers"]
    for p,source in projected.items():
        check(all(r["answer"]==table[p][r["id"].removeprefix(p+"-")] for r in source["facts"][12:]),
              "response mismatch")
    return projected


def preserve(w):
    check(hashed(w/"original.json")==ORIGINAL,"ledger changed")
    base=read(w/"original.json")
    for name,(size,h) in base["files"].items():
        p=ROOT/name
        check(p.stat().st_size==size and hashed(p)==h,"changed "+name)
    def git(*args):
        return subprocess.check_output(["git","--no-optional-locks",*args],cwd=ROOT)
    status=git("status","--short","-uall").decode().splitlines()
    check(set(base["status"])<=set(status) and base["diff"]==[
        sha256(git("diff",*args,"--no-ext-diff")).hexdigest() for args in ([],["--cached"])],"git drift")
    return dict(FLAGS,protected=len(base["files"]),changed=[],ledger=ORIGINAL,git_diff=base["diff"])


def manifest(w):
    pre=read(w/"precheck.json")
    check(pre["original"]==ORIGINAL and pre["tests"]==358 and pre["copy_matches"] and
          [x["exit"] for x in pre["log"]]==[0,0,0],"I0")
    public=public_inputs()
    protocol=public["protocol"]
    arms=list(protocol["arms"])
    tracks=[t["id"] for t in protocol["tracks"]]
    order=protocol["order_of_release"]
    check(len(arms)==len(tracks)==3 and len(order)==2 and protocol["budgets"]==[0,1,2],"schedule")
    plan=dict(arms=arms,tracks=tracks,prefixes=[order[:n] for n in protocol["budgets"]],
              branch_events=protocol["branch_events"],snapshots=27,withdrawals=21,
              transfer_inputs=6,transfer_rows=162,excluded_probe=public["diagnostic"]["id"],
              transfer_overlap_limit=0,projection=protocol["projection"],
              projection_requires="fit_seal_and_search_process_exit",
              scoring_requires="prediction_seal_and_projection_process_exit",
              teaching_released=False,released_answers=0,transfer_released=False,scoring_released=False)
    return dict(FLAGS,phase="4C",stage="I1",parent=parents(),precheck=hashed(w/"precheck.json"),
                python=sys.version.split()[0],public=signatures(),protocol=digest(protocol),
                code={k:hashed(ROOT/k) for k in CODE},initial=initial(protocol),plan=plan)


def baseline_checks(m):
    # Public preflight only. Each process gets one purpose, one grammar and no future events.
    public=public_inputs()
    protocol=public["protocol"]
    logs={}
    for track in protocol["tracks"]:
        if track["teach"]:continue
        job=m["initial"][track["purpose"]]
        for arm in protocol["arms"]:
            data=dict(small=config(protocol,arm,"D24"),large=config(protocol,arm,"D32"),
                      track=track,scope=job["scope"],rows=job["facts"],probe=public["diagnostic"])
            result=isolated("representation_trial",WORK,data)
            check(result["reads"]==result["files"],"unexpected reads")
            out=result.pop("output")
            check(out["restriction_equal"] and out["evidence"]==digest(job["facts"]),"preflight")
            if arm=="G0":
                # Outside the isolated worker, verify against the four-reply parent.
                parent=location("v04b","run01")
                purpose=track["purpose"]
                h=read(parent/"histories.json")["items"][purpose+"/split/4"]
                archived=read(parent/"pools.json")["items"][purpose]["pool"]["groups"]
                expected={archived[k]["bits"]:archived[k]["rule"] for k in h[-1]["before"]["ids"]}
                check(expected==out["small"]["rules"],"G0 replay")
            logs[track["id"]+"/"+arm]=dict(result,output_hash=digest(out),exposed=data,
                small_hash=digest(out["small"]),large_hash=digest(out["large"]),
                diagnostic_hash=digest(out["diagnostic"]),restriction_equal=True)
    return dict(FLAGS,stage="I1",checks=logs)


def unit_tests(code):
    cmd=["-m","unittest","discover","-s","tests","-p","test_representation.py","-v"]
    proc=subprocess.run([sys.executable,"-B","-X","utf8",*cmd],cwd=ROOT,capture_output=True)
    log=proc.stderr.decode("utf8")
    names=[line.split()[0] for line in log.splitlines() if line.rstrip().endswith(" ... ok")]
    check(proc.returncode==0 and len(names)==11 and "skipped" not in log,log[-800:])
    return dict(FLAGS,passed=True,command=cmd,names=names,code=code)


def run(w,again):
    if again:
        seal=verify(w,"protocol_seal.json")
        check(seal["digest"]==digest({k:v for k,v in seal.items() if k!="digest"}) and
              seal["parent"]==hashed(w/"precheck.json") and seal["run"]==w.name,"protocol seal")
    else:
        check(not any((w/k).exists() for k in ("protocol_seal.json","manifest.json","error.json")),
              "reserved run")
    protected=preserve(w)
    m=manifest(w)
    tests=unit_tests(m["code"])
    checks=baseline_checks(m)
    proc=subprocess.run([sys.executable,"-B","-X","utf8","report_representation.py"],
                        cwd=ROOT,input=canonical(checks),capture_output=True,timeout=300)
    check(proc.returncode==0,proc.stderr.decode("utf8")[-1000:])
    from phase4_io import parse
    independent=parse(proc.stdout)
    check(independent["passed"] and independent["input"]==digest(checks),"independent check")
    artifacts={"manifest.json":m,"preservation.json":protected,"public_checks.json":checks,"tests_i1.json":tests,
               "preflight_audit.json":independent}
    if again:
        check(all(read(w/k)==v for k,v in artifacts.items()),"replay drift")
    else:
        for k,v in artifacts.items():store(w/k,v)
    fixed={k:hashed(w/k) for k in (*artifacts,"original.json","precheck.json","setup.json")}
    check(read(w/"tests_i1.json")["passed"] and read(w/"tests_i1.json")["code"]==m["code"],"test version")
    body=dict(FLAGS,run=w.name,stage="I1",parent=m["precheck"],files=fixed,
              next_block="R1",fit_sealed=False,experiment_complete=False)
    seal=dict(body,digest=digest(body))
    check(manifest(w)==m and protected==preserve(w),"changed before seal")
    if not again:store(w/"protocol_seal.json",seal)
    check(verify(w,"protocol_seal.json")==seal,"seal mismatch")
    print("I1",w.name,"sha256",hashed(w/"protocol_seal.json"),"next R1")


if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("--run",required=True)
    mode=ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--freeze",action="store_true")
    mode.add_argument("--verify",action="store_true")
    args=ap.parse_args()
    folder=location("v04c",args.run)
    try:
        run(folder,args.verify)
    except Exception as exc:
        if args.freeze and folder.exists() and not (folder/"protocol_seal.json").exists() and not (folder/"error.json").exists():
            store(folder/"error.json",dict(FLAGS,status="error",stage="I1",reason=str(exc),score=None))
        raise
