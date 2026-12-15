"""Offline controller. Stage boundaries are separate processes and sealed files."""
import argparse,sys,subprocess,tempfile
from pathlib import Path
from phase4_io import (KIT,ROOT,FLAGS,check,read,fields,store,digest,hashed,location,
                       publish,verify,isolated,canonical)
from phase4_guard import kit
from review_phase4a import validate

CODE=("demo_synthesis.py","phase4_io.py","rule_space.py","question_plan.py",
      "synthetic_responder.py","project_synthesis.py")
PLAN=("rule_space.py","question_plan.py")
PARENT="276dfb5d873c42303f6982fa800c13517abe6ec506b414f2bec6d4436645d50e"


def manifest(parent):
    gate=validate(location("v04a",parent))
    check(gate==PARENT,"unexpected parent gate")
    return dict(FLAGS,parent=parent,gate=gate,kit=kit(),python=sys.version.split()[0],
                code={f:hashed(ROOT/f) for f in CODE})


def call(module,files,data):
    result=isolated(module,files,data)
    out=result.pop("output")
    check(result["files"]==result["reads"],"unaudited read")
    return out,dict(result,output_hash=digest(out))


def ask(p,q,lock,expected,source):
    check(hashed(lock)==expected,"selection not fixed")
    fixed=read(lock)
    check(fixed["branch"][0]==p and fixed["selected"]==q,"incorrect request")
    # Copy opaque bytes, never decode them into the planner or the controller.
    data=dict(purpose=p,qid=q,table=source.read_bytes().hex())
    a,audit=call("synthetic_responder",["synthetic_responder.py"],data)
    fields(a,"purpose qid answer ref")
    check(a["purpose"]==p and a["qid"]==q,"wrong response")
    return a,audit


def trial(w,key,pool,qs,policy,budget,source):
    d=dict(pool=pool,questions=qs,policy=policy,budget=budget,answers=[],parent=None,withdraw=[])
    steps=[]
    while True:
        s,audit=call("question_plan",PLAN,d)
        check(s["parent"]==d["parent"] and s["head"]==digest([pool["evidence"],d["answers"],[]]),"head")
        item=dict(before=s,audit=audit)
        steps.append(item)
        if s["stop"]:break
        q=s["selected"]
        check(len(steps)<=budget and q not in {a["qid"] for a in d["answers"]},"budget")
        path=w/(key.replace("/","_")+"_"+str(len(steps))+".json")
        item["lock"]=store(path,dict(FLAGS,**s))
        a,item["responder"]=ask(pool["purpose"],q,path,item["lock"],source)
        item["reply"]=a
        d["answers"].append(a)
        d["parent"]=s["snapshot_id"]
    check(s["stop"] in ("budget","exhausted","no_split","hypothesis_gap"),"reply failure "+s["stop"])
    withdrawn=None
    if d["answers"]:
        t=dict(d,parent=s["snapshot_id"],withdraw=[d["answers"][0]["ref"]])
        after,record=call("question_plan",PLAN,t)
        withdrawn=dict(withdraw=t["withdraw"],after=after,audit=record,
                       returned=sorted(set(after["ids"])-set(s["ids"])),old_current=False)
    return steps,withdrawn


def collect(w,parent):
    m=manifest(parent)
    w.mkdir(exist_ok=False,parents=True)
    store(w/"manifest.json",m)
    c=read(KIT/"inputs/4b/search.json")
    common=read(KIT/"inputs/common/confirmations.json")
    q=read(KIT/"inputs/4b/questions.json")
    fields(c,"schema known_symbols other_counts atoms size_eq allow_negation max_literals_per_term max_terms max_term_combinations policies budgets purposes question_cost")
    fields(common,"synthetic schema stage scope known_symbols purposes")
    fields(q,"synthetic items")
    check(common["synthetic"] and q["synthetic"] and c["known_symbols"]==common["known_symbols"]
          and len(q["items"])==4 and c["question_cost"]==1,"input")
    pools={}
    histories={}
    withdrawals={}
    inputs={}
    plans={}
    for p in c["purposes"]:
        job=dict(config=dict(c,purposes=[p]),scope=common["scope"],purpose=p,facts=common["purposes"][p])
        inputs[p]=job
        result,audit=call("rule_space",["rule_space.py"],dict(job,plan=True))
        plans[p]=dict(result,audit=audit)
    store(w/"preflight.json",dict(FLAGS,plans=plans))
    check(all(r["status"]=="planned" for r in plans.values()),"search incomplete")
    for p,job in inputs.items():
        pool,record=call("rule_space",["rule_space.py"],job)
        check(pool["combinations"]==plans[p]["combinations"] and len(job["facts"])==12,"search")
        pools[p]=dict(pool=pool,audit=record,exposed=job)
        for policy in c["policies"]:
            for b in c["budgets"]:
                key=f"{p}/{policy}/{b}"
                h,r=trial(w,key,pool,q["items"],policy,b,KIT/"responder/answers.json")
                histories[key]=h
                if r:withdrawals[key]=r
    check(len(histories)==30 and manifest(parent)==m,"drift")
    domain=dict(FLAGS,config=c,states=pool["identity"]["domain"],version=pool["identity"]["feature"])
    publish(w,{"domain.json":domain,"pools.json":dict(FLAGS,items=pools),
               "questions.json":dict(FLAGS,items=q["items"]),
               "histories.json":dict(FLAGS,items=histories),
               "withdrawals.json":dict(FLAGS,items=withdrawals)},"pool_seal.json",
            dict(fixed={f.name:hashed(f) for f in w.glob("*.json")}))
    print("sealed",len(histories),"trials",len(withdrawals),"withdrawals",flush=True)


def project(w,parent):
    check(read(w/"manifest.json")==manifest(parent),"changed configuration")
    seal=verify(w,"pool_seal.json")
    check(all(hashed(w/k)==v for k,v in seal["fixed"].items()),"selection change")
    histories=read(w/"histories.json")["items"]
    pools=read(w/"pools.json")["items"]
    check(len(histories)==30 and all(h[-1]["before"]["stop"] for h in histories.values()),"not fixed")
    fixed=hashed(w/"pool_seal.json")
    raw=read(KIT/"final/cards.json")
    cards=raw.get("items",raw.get("cards"))
    if isinstance(cards,dict):cards=[dict(id=k,methods=v) for k,v in cards.items()]
    check(isinstance(cards,list) and len(cards)==8,"card format")
    results={}
    for key,h in histories.items():
        s=h[-1]["before"]
        pool=pools[s["branch"][0]]["pool"]
        inp=dict(features={k:pool["config"][k] for k in ("known_symbols","other_counts")},
                 vectors=[pool["groups"][k]["bits"] for k in s["ids"]],cards=cards)
        out,record=call("project_synthesis",[*PLAN,"project_synthesis.py"],inp)
        results[key]=dict(snapshot=s["snapshot_id"],predictions=out,audit=record)
    check(hashed(w/"pool_seal.json")==fixed and manifest(parent)==read(w/"manifest.json"),"stale")
    verify(w,"pool_seal.json")
    publish(w,{"predictions.json":dict(FLAGS,items=results)},"prediction_seal.json",dict(parent=fixed))
    print("sealed projections",len(results))


def run(w,parent):
    check(not w.exists() and w.resolve().is_relative_to(ROOT),"existing or unsafe destination")
    try:
        for stage in ("collect","project"):
            subprocess.run([sys.executable,"-B",str(Path(__file__).resolve()),"--stage",stage,
                            "--run",str(w),"--from-4a",parent],cwd=ROOT,check=True)
    except Exception as e:
        if w.is_dir():store(w/"error.json",dict(FLAGS,status="error",stage=stage,score=None,reason=str(e)))
        raise


if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("--run",required=True)
    ap.add_argument("--from-4a",required=True,dest="parent")
    ap.add_argument("--stage",choices=["collect","project"])
    a=ap.parse_args()
    if not a.stage:run(location("v04b",a.run),a.parent)
    else:
        path=Path(a.run)
        check(path==path.resolve() and path.is_relative_to(ROOT) and path.name.startswith("run"),"stage")
        (collect if a.stage=="collect" else project)(path,a.parent)
