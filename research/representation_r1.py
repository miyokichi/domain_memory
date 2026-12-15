"""Append-only R1. Close all D32 initial pools before processing the first public question."""
import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

from phase4_io import (FLAGS,ROOT,check,fields,read,hashed,digest,location,verify,isolated,
                       publish,store,canonical,sha256)
from demo_representation import WORK,public_inputs
from representation_space import config

I1="626a678a6832c5a1da8522c81a7ec94224a7fc6de1fab20b1c3a22ec77a77c7e"
R1_EVENT=ROOT/"v04c_start/events/teaching.json"
EVENT_PIN="cc6933d8875a431c1a2fcdb90fe768a66a670cd915afe720c3c8af74807f1676"
CHECK_MODULES=("audit_space.py","report_representation.py","audit_representation_r1.py")
SEED_MODULES=("rule_space.py","representation_space.py","representation_seed.py")
CODE=("representation_r1.py","representation_seed.py","representation_probe.py",
      "audit_representation_r1.py","tests/test_representation_r1.py")
POOL_SEAL="r1_pool_seal.json"
SEAL="r1_seal.json"


def protect(w):
    check(hashed(w/"protocol_seal.json")==I1,"wrong protocol")
    fixed=verify(w,"protocol_seal.json")
    m=read(w/"manifest.json")
    check(fixed["run"]==w.name and fixed["next_block"]=="R1" and not fixed["fit_sealed"]
          and fixed["digest"]==digest({k:v for k,v in fixed.items() if k!="digest"})
          and fixed["parent"]==hashed(w/"precheck.json"),"wrong stage")
    check(all(hashed(ROOT/name)==h for name,h in m["code"].items()),"I1 code drift")
    public=public_inputs()
    check(digest(public["protocol"])==m["protocol"] and hashed(R1_EVENT)==EVENT_PIN,"release changed")
    # The old experiments are not a source of evidence in R1. Check metadata
    # without opening any archived final inputs, answers or score files.
    ledger=read(w/"original.json")
    stats={}
    for k,(size,_) in ledger["files"].items():
        path=ROOT/k
        stat=path.stat()
        check(path.resolve()==path and stat.st_nlink==1 and stat.st_size==size,"changed "+k)
        stats[k]=stat.st_size
    for phase,run,key in [("v04a","run02","4A"),("v04b","run01","4B")]:
        check(hashed(location(phase,run)/"gate.json")==m["parent"]["gates"][key],"old gate")
    for args,h in zip(([],["--cached"]),ledger["diff"],strict=True):
        diff=subprocess.check_output(["git","--no-optional-locks","diff",*args,"--no-ext-diff"],cwd=ROOT)
        check(sha256(diff).hexdigest()==h,"git drift")
    return dict(FLAGS,protocol_seal=I1,event=EVENT_PIN,code={k:hashed(ROOT/k) for k in CODE},
                original_count=len(stats),metadata=digest(stats),git_diff=ledger["diff"])


def seed_input(public,manifest,key,event=None):
    protocol=public["protocol"]
    name,arm=key.split("/")
    track=next(t for t in protocol["tracks"] if t["id"]==name)
    purpose=track["purpose"]
    origin=manifest["initial"][purpose]
    rows=list(origin["facts"])
    probe=public["diagnostic"]
    check(len(rows)==16 and origin["scope"]["purpose"]==purpose,"initial scope")
    if track["teach"]:
        check(isinstance(event,dict) and event==read(R1_EVENT) and hashed(R1_EVENT)==EVENT_PIN,"wrong event")
        fields(event,"id purpose scope case_id answer source kind synthetic applies_to_track")
        check(event["purpose"]==purpose and event["scope"]=="common/"+purpose and
              event["applies_to_track"]==name and event["synthetic"] is True and
              event["case_id"]==probe["id"] and probe["complete"] is True,"event scope")
        rows.append(dict(id=event["id"],answer=event["answer"],methods=probe["methods"],ref=event["source"]))
    else:
        check(event is None,"teaching forbidden")
    return dict(small=config(protocol,arm,"D24"),large=config(protocol,arm,"D32"),
                scope=origin["scope"],track=track,rows=rows,probe=probe)


def probe_input(job,result,public,parent_hash):
    check(result["evidence"]==digest(job["rows"]) and result["track"]==job["track"]["id"] and
          result["arm"]==job["large"]["arm"],"wrong pool")
    order=public["protocol"]["order_of_release"]
    question=public["questions"]["items"][0]
    check(question["id"]==order[0] and public["protocol"]["cost_per_confirmation"]==1,"first probe")
    body=dict(config=job["large"],scope=job["scope"],track=job["track"]["id"],
              evidence_refs=[digest(r) for r in job["rows"]],rules=result["large"]["rules"])
    return dict(body,question=question,parent=dict(snapshot_id=digest(body),pool_seal=parent_hash))


def invoke(module,files,job):
    log=isolated(module,files,job)
    output=log.pop("output")
    check(log["files"]==log["reads"] and log["input"]==digest(job),"worker audit")
    return output,dict(log,output_hash=digest(output))


def independently(job):
    result,log=invoke("audit_representation_r1",CHECK_MODULES,job)
    check(result["verified"] is True,"independent audit")
    return dict(log,verification=result)


def generate(w,out,initial):
    m=read(w/"manifest.json")
    old=read(w/"public_checks.json")["checks"]
    public=public_inputs()
    p=public["protocol"]
    pools,dx,audit={},{},{}
    # Finish the controls before projecting the released event.
    for track in sorted(p["tracks"],key=lambda t:t["teach"]):
        taught=track["teach"]
        for arm in p["arms"]:
            key=track["id"]+"/"+arm
            job=seed_input(public,m,key,read(R1_EVENT) if taught else None)
            if taught:
                result,log=invoke("representation_seed",SEED_MODULES,job)
                check(job["rows"][:-1]==m["initial"][track["purpose"]]["facts"],"teaching delta")
            else:
                check(job==old[key]["exposed"],"control exposure changed")
                result,log=invoke("representation_trial",WORK,job)
                check(all(v==old[key][k] for k,v in log.items()),"control changed")
            validation=independently(dict(job=job,result_hash=digest(result)))
            pools[key]=dict(input=job,output=result)
            dx[key]=result["diagnostic"]
            audit[key]=dict(worker=log,independent=validation,control_match=True if not taught else None,
                            evidence_count=len(job["rows"]))
    check(len(pools)==9 and {k for k,v in audit.items() if v["control_match"]}==set(old),"series")
    check(protect(w)==initial,"source drift")
    publish(out,{"pools.json":dict(FLAGS,items=pools),"diagnostic.json":dict(FLAGS,items=dx),
                 "r1_initial_audit.json":dict(FLAGS,items=audit,source=initial)},
            POOL_SEAL,dict(parent=I1,stage="R1-initial",event=EVENT_PIN,series=sorted(pools)))


def commit_question(w,out,initial):
    seal=verify(out,POOL_SEAL)
    check(seal["parent"]==I1 and read(out/"r1_initial_audit.json")["source"]==initial,"pool lineage")
    parent=hashed(out/POOL_SEAL)
    public=public_inputs()
    p=public["protocol"]
    pools=read(out/"pools.json")["items"]
    expected=sorted(t["id"]+"/"+arm for t in p["tracks"] for arm in p["arms"])
    check(sorted(pools)==expected==seal["series"],"coverage")
    snapshots,logs={},{}
    for key in expected:
        entry=pools[key]
        data=probe_input(entry["input"],entry["output"],public,parent)
        snapshot,record=invoke("representation_probe",[*WORK,"representation_probe.py"],data)
        validation=independently(dict(job=data,snapshot=snapshot))
        check(snapshot["parent"]==data["parent"],"stale vote")
        snapshots[key]=snapshot
        logs[key]=dict(worker=record,independent=validation,parent=data["parent"],
                       evidence_refs=data["evidence_refs"],cost_spent=0)
    check(hashed(out/POOL_SEAL)==parent and verify(out,POOL_SEAL)==seal and protect(w)==initial,"drift")
    body=dict(FLAGS,order=p["order_of_release"],budget=0,received=0,items=snapshots)
    publish(out,{"before_c01.json":body,"r1_audit.json":dict(FLAGS,items=logs,source=initial)},
            SEAL,dict(parent=parent,protocol_seal=I1,event=EVENT_PIN,run=w.name,stage="R1",
                      next_block="R2",question=body["order"][0],series=expected,received=0,
                      fit_sealed=False,experiment_complete=False))


def execute(w,again):
    initial=protect(w)
    old=read(w/"original.json")["files"]
    def mtimes():
        return [(ROOT/k).stat().st_mtime_ns for k in old]
    before=mtimes()
    if again:
        verify(w,POOL_SEAL)
        verify(w,SEAL)
    else:
        check(not any((w/k).exists() for k in (SEAL,POOL_SEAL,"r1_error.json")),"reserved")
    with tempfile.TemporaryDirectory(dir=w) as t:
        temp=Path(t)
        generate(w,temp,initial)
        commit_question(w,temp,initial)
        names=sorted(x.name for x in temp.iterdir() if x.name not in (POOL_SEAL,SEAL))+[POOL_SEAL,SEAL]
        check(protect(w)==initial and mtimes()==before,"input changed before seal")
        if again:
            check(all(hashed(temp/k)==hashed(w/k) for k in names),"replay mismatch")
        else:
            check(all(not (w/k).exists() for k in names),"existing records")
            for name in names:(temp/name).rename(w/name)
    check(verify(w,SEAL)["parent"]==hashed(w/POOL_SEAL) and verify(w,POOL_SEAL)["parent"]==I1,"chain")
    for name in names:print(name,hashed(w/name))


if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("--run",required=True)
    action=ap.add_mutually_exclusive_group(required=True)
    action.add_argument("--freeze",action="store_true")
    action.add_argument("--verify",action="store_true")
    args=ap.parse_args()
    w=location("v04c",args.run)
    try:execute(w,args.verify)
    except Exception as exc:
        if args.freeze and w.is_dir() and not (w/SEAL).exists() and not (w/"r1_error.json").exists():
            store(w/"r1_error.json",dict(FLAGS,stage="R1",status="error",reason=str(exc),score=None))
        raise
