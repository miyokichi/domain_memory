"""R2 controller. Replay only the sealed initial pools and the first released event."""
import argparse
import tempfile
from pathlib import Path
from phase4_io import (ROOT,FLAGS,check,fields,read,hashed,digest,location,verify,publish,store)
from demo_representation import WORK,public_inputs
from representation_r1 import (I1,POOL_SEAL as OLD_POOLS,SEAL as OLD_SEAL,protect,invoke,independently)
from representation_trial import current
from audit_space import universe,coord

PREVIOUS="d30c1746d784913fd865df7ad6f1adba5393d07f88a975b617f284eaadfd5d29"
EVENT=ROOT/"v04c_start/events/c01.json"
PIN="c984db674bf92181b391ef43d10437ef04ba6ad37d9478199f78375bf9ef2f80"
POOL_SEAL="r2_pool_seal.json"
SEAL="r2_seal.json"
CODE=("representation_r2.py","representation_prefix.py","tests/test_representation_r2.py")


def guard(w):
    check(hashed(w/OLD_SEAL)==PREVIOUS,"R1 mismatch")
    old=verify(w,OLD_SEAL)
    check(old["parent"]==hashed(w/OLD_POOLS) and verify(w,OLD_POOLS)["parent"]==I1
          and old["run"]==w.name and old["next_block"]=="R2" and old["received"]==0,"wrong release")
    check(protect(w)==read(w/"r1_audit.json")["source"],"R1 source changed")
    check(hashed(EVENT)==PIN,"wrong event")
    return dict(FLAGS,protocol_seal=I1,r1_seal=PREVIOUS,event=PIN,code={k:hashed(ROOT/k) for k in CODE})


def load_jobs(w):
    guard(w)
    public=public_inputs()
    protocol=public["protocol"]
    q=public["questions"]["items"][0]
    event=read(EVENT)
    fields(event,"id synthetic source records")
    check(event["id"]==q["id"]==protocol["order_of_release"][0] and event["synthetic"] is True
          and protocol["cost_per_confirmation"]==1 and protocol["response_mode"]=="exogenous_prefix",
          "wrong prefix")
    by_purpose={r["purpose"]:r for r in event["records"]}
    check(set(by_purpose)=={t["purpose"] for t in protocol["tracks"]} and
          len({r["id"] for r in event["records"]})==len(event["records"])==len(by_purpose),"purpose coverage")
    inputs=read(w/"pools.json")["items"]
    prior=read(w/"before_c01.json")["items"]
    audit=read(w/"r1_audit.json")["items"]
    keys={t["id"]+"/"+a for t in protocol["tracks"] for a in protocol["arms"]}
    check(len(keys)==9 and keys==set(inputs)==set(prior)==set(audit),"R1 coverage")
    jobs={}
    for key in sorted(keys):
        before=prior[key]
        initial=inputs[key]["input"]
        rules=inputs[key]["output"]["large"]["rules"]
        refs=audit[key]["evidence_refs"]
        check(before["question"]==q and digest(rules)==before["candidate_hash"]
              and digest(refs)==before["evidence"] and digest(initial["large"])==before["grammar"]
              and initial["scope"]==before["scope"] and key==before["track"]+"/"+initial["large"]["arm"],
              "mixed series")
        p=before["scope"]["purpose"]
        jobs[key]=dict(config=initial["large"],scope=before["scope"],track=before["track"],
                       evidence_refs=refs,rules=rules,question=q,source=event["source"],record=by_purpose[p],
                       parent=dict(snapshot_id=before["snapshot_id"],seal=PREVIOUS))
    check(hashed(EVENT)==PIN,"event drift")
    return jobs


def compare(job,state,prior):
    """Reconstruct the transition by set difference from the pre-disclosure ID partition."""
    current(prior,job["parent"]["snapshot_id"])
    current(state,state["snapshot_id"])
    c=job["config"]
    domain=universe(c)
    i=domain.index(coord(c,job["question"]["methods"]))
    ids={digest(dict(grammar=c,scope=job["scope"],order=domain,vector=v)):v for v in job["rules"]}
    answers={k:"include" if v[i]=="1" else "exclude" for k,v in ids.items()}
    check(answers==prior["votes"] and job["question"]==prior["question"],"prior votes")
    answer=job["record"]["answer"]
    planned=prior["if_answer"][answer]
    expected=sorted(k for k,value in answers.items() if value==answer)
    removed=sorted(set(answers)-set(expected))
    check(state["live"]==expected and state["rejected"]==removed==planned["reject"]
          and len(expected)==planned["remaining"] and
          state["rules"]=={ids[k]:job["rules"][ids[k]] for k in expected},"actual IDs disagree")
    fact=dict(record=job["record"],question=job["question"]["id"],methods=job["question"]["methods"],
              source=job["source"])
    check(state["confirmation"]==fact and state["evidence_refs"]==job["evidence_refs"]+[digest(fact)]
          and state["parent"]==job["parent"] and state["cost_spent"]==prior["cost"]==1
          and all(state[k]==job[k] for k in ("scope","track","config")),"transition provenance")
    check(state["status"]==("hypothesis_gap" if not expected else
          "candidate_only" if len(expected)==1 else "investigating"),"status")
    return dict(matched=True,before=len(ids),remaining=len(expected),rejected=len(removed),
                shared_refuted=prior["kind"]=="shared" and not expected,prior=prior["snapshot_id"],
                planned=digest(planned),actual=state["snapshot_id"])


def project(state,pool_seal):
    current(state,state["snapshot_id"])
    public=public_inputs()
    question=public["questions"]["items"][1]
    check([state["confirmation"]["question"],question["id"]]==public["protocol"]["order_of_release"],
          "disclosure order")
    return dict(config=state["config"],scope=state["scope"],track=state["track"],rules=state["rules"],
                evidence_refs=state["evidence_refs"],question=question,
                parent=dict(snapshot_id=state["snapshot_id"],pool_seal=pool_seal))


def worker(job):
    return invoke("representation_prefix",[*WORK,"representation_prefix.py"],job)


def transition(w,out,source):
    jobs=load_jobs(w)
    prior=read(w/"before_c01.json")["items"]
    states,logs={},{}
    for key,job in jobs.items():
        state,log=worker(job)
        matched=compare(job,state,prior[key])
        states[key]=state
        logs[key]=dict(worker=log,comparison=matched,confirmation_id=job["record"]["id"],
                       purpose=job["scope"]["purpose"])
    check(guard(w)==source,"input drift")
    publish(out,{"after_c01.json":dict(FLAGS,budget=1,received=1,items=states),
                 "r2_transition_audit.json":dict(FLAGS,items=logs,source=source)},
            POOL_SEAL,dict(parent=PREVIOUS,stage="R2-confirmed",event=PIN,series=sorted(states)))


def commit_next(w,out,source):
    seal=verify(out,POOL_SEAL)
    parent=hashed(out/POOL_SEAL)
    check(seal["parent"]==PREVIOUS and seal["series"]==read(w/OLD_SEAL)["series"],"transition seal")
    states=read(out/"after_c01.json")["items"]
    snapshots,logs={},{}
    for key in seal["series"]:
        job=project(states[key],parent)
        snapshot,log=worker(job)
        validated=independently(dict(job=job,snapshot=snapshot))
        check(sorted(snapshot["votes"])==states[key]["live"],"candidate drift")
        snapshots[key]=snapshot
        logs[key]=dict(worker=log,independent=validated,parent=job["parent"],
                       evidence_refs=job["evidence_refs"],cost_spent=1)
    check(verify(out,POOL_SEAL)==seal and hashed(out/POOL_SEAL)==parent and guard(w)==source,"stale")
    order=public_inputs()["protocol"]["order_of_release"]
    publish(out,{"before_c02.json":dict(FLAGS,order=order,budget=1,received=1,items=snapshots),
                 "r2_audit.json":dict(FLAGS,source=source,items=logs)},SEAL,
            dict(parent=parent,r1_seal=PREVIOUS,protocol_seal=I1,event=PIN,stage="R2",run=w.name,
                 next_block="R3",question=order[1],received=1,series=sorted(snapshots),
                 fit_sealed=False,experiment_complete=False))


def execute(w,again):
    source=guard(w)
    protected=read(w/"original.json")["files"]
    def metadata():
        return [(ROOT/k).stat().st_mtime_ns for k in protected]
    before=metadata()
    if again:
        verify(w,SEAL)
        verify(w,POOL_SEAL)
    else:
        check(not any((w/k).exists() for k in (SEAL,POOL_SEAL,"r2_error.json")),"reserved")
    with tempfile.TemporaryDirectory(dir=w) as t:
        temp=Path(t)
        transition(w,temp,source)
        commit_next(w,temp,source)
        names=sorted(p.name for p in temp.iterdir() if p.name not in (SEAL,POOL_SEAL))+[POOL_SEAL,SEAL]
        check(guard(w)==source and metadata()==before,"input changed before seal")
        if again:
            check(all(hashed(w/k)==hashed(temp/k) for k in names),"replay discrepancy")
        else:
            check(all(not (w/k).exists() for k in names),"existing records")
            for k in names:(temp/k).rename(w/k)
    check(verify(w,SEAL)["parent"]==hashed(w/POOL_SEAL) and verify(w,POOL_SEAL)["parent"]==PREVIOUS,"chain")
    for k in names:print(k,hashed(w/k))


if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("--run",required=True)
    mode=ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--freeze",action="store_true")
    mode.add_argument("--verify",action="store_true")
    args=ap.parse_args()
    w=location("v04c",args.run)
    try:execute(w,args.verify)
    except Exception as exc:
        if args.freeze and w.is_dir() and not (w/SEAL).exists() and not (w/"r2_error.json").exists():
            store(w/"r2_error.json",dict(FLAGS,stage="R2",status="error",reason=str(exc),score=None))
        raise
