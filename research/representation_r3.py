"""Finish the released fit only. The outer controller seals after two child exits."""
import argparse
import subprocess
import sys
from phase4_io import (ROOT,FLAGS,check,fields,text,digest,read,hashed,location,verify,publish,
                       store,canonical,parse,sha256)
from demo_representation import public_inputs
from representation_trial import current,group_id
from representation_space import status
from representation_r1 import invoke
import representation_r2 as r2
from audit_space import universe,coord

PREVIOUS="1016783e53854a191f36f77269c07e7d21da75788d17a69da553af157f5a52ca"
EVENT=ROOT/"v04c_start/events/c02.json"
PIN="1225d9782800801bcc1b06af6ddf7c4f5546c832e2f1d8eedca5bb38713d1d0a"
SEAL="fit_seal.json"
CODE=("representation_r3.py","representation_rebuild.py","audit_representation_r3.py",
      "tests/test_representation_r3.py")


def guard(w):
    check(hashed(w/r2.SEAL)==PREVIOUS,"R2 seal")
    s=verify(w,r2.SEAL)
    check(s["run"]==w.name and s["next_block"]=="R3" and s["received"]==1 and
          s["parent"]==hashed(w/r2.POOL_SEAL) and verify(w,r2.POOL_SEAL)["parent"]==r2.PREVIOUS,
          "R2 lineage")
    check(r2.guard(w)==read(w/"r2_audit.json")["source"],"R2 inputs")
    check(hashed(EVENT)==PIN,"event bytes")
    return dict(FLAGS,protocol_seal=r2.I1,r2_seal=PREVIOUS,event=PIN,code={k:hashed(ROOT/k) for k in CODE})


def prior_inputs(w):
    guard(w)
    return tuple(read(w/f)["items"] for f in ("pools.json","after_c01.json","before_c02.json"))


def jobs(w,last,prior):
    public=public_inputs()
    q=public["questions"]["items"][1]
    event=read(EVENT)
    fields(event,"id synthetic source records")
    p=public["protocol"]
    check(hashed(EVENT)==PIN and event["id"]==p["order_of_release"][1]==q["id"]
          and event["synthetic"] is True and text(event["source"]),"event")
    records={r["purpose"]:r for r in event["records"]}
    check(set(records)=={t["purpose"] for t in p["tracks"]} and
          len(records)==len(event["records"])==len({r["id"] for r in event["records"]}),"record coverage")
    keys={t["id"]+"/"+arm for t in p["tracks"] for arm in p["arms"]}
    check(len(keys)==9 and keys==set(prior)==set(last),"series")
    result={}
    for k in sorted(keys):
        s=last[k]
        vote=prior[k]
        current(vote,vote["snapshot_id"])
        current(s,vote["parent"]["snapshot_id"])
        check(vote["parent"]["pool_seal"]==hashed(w/r2.POOL_SEAL) and vote["question"]==q and
              vote["scope"]==s["scope"] and vote["track"]==s["track"] and
              k==s["track"]+"/"+s["config"]["arm"] and vote["grammar"]==digest(s["config"]) and
              vote["candidate_hash"]==digest(s["rules"]) and vote["evidence"]==digest(s["evidence_refs"])
              and sorted(vote["votes"])==s["live"],"mixed series")
        purpose=s["scope"]["purpose"]
        r=records[purpose]
        fields(r,"id purpose scope answer")
        check(r["scope"]=="common/"+purpose and text(r["id"]) and r["id"]!=s["confirmation"]["record"]["id"]
              and r["answer"] in ("include","exclude"),"record")
        result[k]=dict(config=s["config"],scope=s["scope"],track=s["track"],evidence_refs=s["evidence_refs"],
                       rules=s["rules"],question=q,source=event["source"],record=r,
                       parent=dict(snapshot_id=vote["snapshot_id"],seal=PREVIOUS))
    return result


def stage(key,branch,c,scope,rules,refs,parent,cost,**extra):
    vectors={group_id(c,scope,v):v for v in rules}
    check(len(vectors)==len(rules) and len(refs)==len(set(refs)),"duplicate")
    body=dict(FLAGS,series=key,branch=branch,grammar=digest(c),scope=scope,
              vectors=vectors,rule_hash=digest(rules),evidence_refs=refs,parent=parent,
              cost_spent=cost,status=status(len(vectors)),**extra)
    return dict(body,snapshot_id=digest(body))


def restore(node,head,historical=False):
    current(node,node["snapshot_id"] if historical else head)
    return node["vectors"]


def check_reversal(actual,target):
    for s in (actual,target):restore(s,None,historical=True)
    check(all(actual[k]==target[k] for k in ("grammar","scope","vectors","rule_hash","evidence_refs","status"))
          and actual["snapshot_id"]!=target["snapshot_id"],"withdrawal mismatch")
    try:restore(target,actual["snapshot_id"])
    except ValueError:return True
    raise ValueError("stale snapshot accepted")


def projected_step(job,rules,refs,head):
    return dict(job,rules=rules,evidence_refs=refs,parent=dict(snapshot_id=head,seal=job["parent"]["seal"]))


def rebuild(config,facts):
    data=dict(config=config,facts=facts)
    result,trace=invoke("representation_rebuild",["rule_space.py","representation_space.py",
                        "representation_rebuild.py"],data)
    independent,record=invoke("audit_representation_r3",["audit_space.py","report_representation.py",
                               "audit_representation_r3.py"],dict(data,expected_hash=digest(result)))
    check(independent["passed"],"set enumeration")
    return result,dict(worker=trace,independent=record)


def apply_single(job):
    # Derive expected IDs directly from the state coordinate as a second check.
    result,trace=r2.worker(job)
    c=job["config"]
    domain=universe(c)
    idx=domain.index(coord(c,job["question"]["methods"]))
    ids={digest(dict(grammar=c,scope=job["scope"],order=domain,vector=v)):v for v in job["rules"]}
    keep={k:v for k,v in ids.items() if (v[idx]=="1")==(job["record"]["answer"]=="include")}
    check(result["live"]==sorted(keep) and result["rejected"]==sorted(set(ids)-set(keep))
          and result["rules"]=={v:job["rules"][v] for v in keep.values()},"independent filtering")
    return result,dict(trace,purpose=job["scope"]["purpose"],confirmation=job["record"]["id"],
                       independent_ids=True)


def branches(w):
    source=guard(w)
    pools,last,prior=prior_inputs(w)
    second=jobs(w,last,prior)
    first=r2.load_jobs(w)
    original_votes=read(w/"before_c01.json")["items"]
    check(set(pools)==set(first)==set(second)==set(original_votes),"initial coverage")
    history,logs,final={},{},{}
    for k,j in second.items():
        seed=pools[k]["input"]
        c,scope=j["config"],j["scope"]
        facts=seed["rows"]
        check(c==seed["large"] and scope==seed["scope"] and len(facts)==16+int(seed["track"]["teach"]),
              "initial provenance")
        initial,replay=rebuild(c,facts)
        check(initial==pools[k]["output"]["large"] and initial["rules"]==first[k]["rules"] and
              [digest(x) for x in facts]==first[k]["evidence_refs"],"D32 replay")
        node=stage(k,"0",c,scope,initial["rules"],first[k]["evidence_refs"],
                   original_votes[k]["parent"]["snapshot_id"],0,active=[],rejected=[])
        history[k+"/0"]=node
        logs[k+"/0"]=replay
        for n,job,vote in [(1,first[k],original_votes[k]),(2,j,prior[k])]:
            check(digest(job["rules"])==node["rule_hash"] and job["evidence_refs"]==node["evidence_refs"],
                  "prefix drift")
            step,trace=apply_single(job)
            comparison=r2.compare(job,step,vote)
            if n==1:check(step==last[k],"R2 replay")
            # The worker records one unit per update. The history carries cumulative cost.
            node=stage(k,str(n),c,scope,step["rules"],step["evidence_refs"],node["snapshot_id"],
                       node["cost_spent"]+step["cost_spent"],active=node["active"]+[step["confirmation"]],
                       rejected=step["rejected"],transition=step["snapshot_id"],precommit=vote["snapshot_id"])
            history[k+"/"+str(n)]=node
            logs[k+"/"+str(n)]=dict(worker=trace,comparison=comparison)
            if n==2:final[k]=step
    original=digest(history)
    withdrawals={}
    heads={}
    for k,j in second.items():
        c,scope=j["config"],j["scope"]
        root=history[k+"/2"]
        heads[k]=root["snapshot_id"]
        facts=pools[k]["input"]["rows"]
        initial=pools[k]["output"]["large"]["rules"]
        for op in (["R1","R2","RT"] if pools[k]["input"]["track"]["teach"] else ["R1","R2"]):
            parent=withdrawals[k+"/R1"] if op=="R2" else root
            active=facts
            rules=initial
            audit={}
            if op=="RT":
                # Remove the teaching row first. No N0 pool is supplied to this recomputation.
                active=facts[:-1]
                check(len(active)==16 and facts[-1]["id"] not in {r["id"] for r in active},"teaching provenance")
                start,audit["seed"]=rebuild(c,active)
                rules=start["rules"]
                actions=[first[k],second[k]]
                target="N0/"+c["arm"]+"/2"
                removed=[facts[-1]["id"]]
            elif op=="R1":
                actions=[first[k]]
                target=k+"/1"
                removed=[second[k]["record"]["id"]]
            else:
                actions=[]
                target=k+"/0"
                removed=parent["withdrawn"]+[first[k]["record"]["id"]]
            refs=[digest(r) for r in active]
            events=[]
            head=parent["snapshot_id"]
            for job in actions:
                result,trace=apply_single(projected_step(job,rules,refs,head))
                audit[job["question"]["id"]]=trace
                rules,refs,head=result["rules"],result["evidence_refs"],result["snapshot_id"]
                events.append(result["confirmation"])
            node=stage(k,op,c,scope,rules,refs,parent["snapshot_id"],2,active=events,withdrawn=removed)
            check(check_reversal(node,history[target]) and node["active"]==history[target]["active"],
                  "evidence mismatch")
            check(set(removed).isdisjoint(x["record"]["id"] for x in events),"revoked fact")
            try:restore(parent,node["snapshot_id"])
            except ValueError:pass
            else:raise ValueError("withdrawn head accepted")
            restore(parent,None,historical=True)
            path=k+"/"+op
            withdrawals[path]=node
            logs[path]=dict(recomputation=audit,reference=target,matched=True,obsolete_rejected=True,
                            restored=sorted(set(node["vectors"])-set(parent["vectors"])))
            heads[path]=node["snapshot_id"]
    check(digest(history)==original and len(history)==27 and len(withdrawals)==21 and len(final)==9,"coverage")
    check(len(set(heads.values()))==len(heads) and len(logs)==48 and guard(w)==source,"lineage")
    return {"after_c02.json":dict(FLAGS,items=final,received=2,step_cost=1,budget=2),
            "history.json":dict(FLAGS,items=history,main_heads={k:heads[k] for k in final}),
            "withdrawals.json":dict(FLAGS,items=withdrawals,heads={k:heads[k] for k in withdrawals}),
            "r3_audit.json":dict(FLAGS,source=source,items=logs,one_record_per_update=True,
                                 original_history_unchanged=True,autonomous_questions=0)}


def child(w):
    proc=subprocess.run([sys.executable,"-B","-X","utf8","representation_r3.py","--run",w.name,"--build"],
                        cwd=ROOT,stdin=subprocess.DEVNULL,capture_output=True,timeout=300)
    check(proc.returncode==0,proc.stderr.decode("utf8","replace")[-1400:])
    return parse(proc.stdout)


def verify_fit(w):
    s=verify(w,SEAL)
    check(s["parent"]==PREVIOUS and s["event"]==PIN and s["next_block"]=="T1" and
          s["digest"]==digest({k:v for k,v in s.items() if k!="digest"}) and
          s["run"]==w.name and s["fit_sealed"] and not s["experiment_complete"],"fit lineage")
    check(guard(w)==read(w/"r3_audit.json")["source"],"R3 sources")
    for k,h in s["previous_files"].items():check(hashed(w/k)==h,"changed "+k)
    replay=read(w/"fit_replay.json")
    check(replay["identical"] and replay["exited"]==2 and
          all(s["files"][k]==h for k,h in replay["hashes"].items()),"replay")
    for name,n in (("history.json",27),("withdrawals.json",21)):
        nodes=read(w/name)["items"]
        check(len(nodes)==n,"node count")
        for node in nodes.values():restore(node,None,historical=True)
    for k in s["files"]:print(k,hashed(w/k))
    print(SEAL,hashed(w/SEAL))


def freeze(w):
    check(not (w/SEAL).exists() and not (w/"r3_error.json").exists(),"reserved")
    source=guard(w)
    ledger=read(w/"original.json")["files"]
    def times():return [(ROOT/k).stat().st_mtime_ns for k in ledger]
    before=times()
    previous={}
    for name in ("protocol_seal.json",r2.OLD_POOLS,r2.OLD_SEAL,r2.POOL_SEAL,r2.SEAL):
        previous[name]=hashed(w/name)
        previous.update(verify(w,name)["files"])
    first=child(w)
    replay=child(w)
    check(canonical(first)==canonical(replay),"separate process replay")
    check(source==guard(w) and before==times() and all(hashed(w/k)==h for k,h in previous.items()),"drift")
    hashes={k:sha256(canonical(obj)+b"\n").hexdigest() for k,obj in first.items()}
    first["fit_replay.json"]=dict(FLAGS,identical=True,exited=2,hashes=hashes,
                                  history=27,withdrawals=21,source=source)
    files=dict(hashes,**{"fit_replay.json":sha256(canonical(first["fit_replay.json"])+b"\n").hexdigest()})
    record=dict(run=w.name,stage="R3",parent=PREVIOUS,event=PIN,protocol_seal=r2.I1,previous_files=previous,
                fit_sealed=True,experiment_complete=False,search_exited=True,next_block="T1",
                received=2,history=27,withdrawals=21,transfer_released=False,scoring_released=False)
    record["digest"]=digest(dict(FLAGS,files=files,**record))
    publish(w,first,SEAL,record)
    verify_fit(w)


if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("--run",required=True)
    mode=ap.add_mutually_exclusive_group(required=True)
    for option in ("build","freeze","verify"):mode.add_argument("--"+option,action="store_true")
    args=ap.parse_args()
    w=location("v04c",args.run)
    if args.build:
        check(not (w/SEAL).exists(),"fit already sealed")
        sys.stdout.buffer.write(canonical(branches(w)))
    elif args.verify:verify_fit(w)
    else:
        try:freeze(w)
        except Exception as exc:
            if w.is_dir() and not (w/SEAL).exists() and not (w/"r3_error.json").exists():
                store(w/"r3_error.json",dict(FLAGS,stage="R3",status="error",reason=str(exc),score=None))
            raise
