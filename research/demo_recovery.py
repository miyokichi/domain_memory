"""4A controller. The legacy replay and each prediction have separate inputs."""
import argparse
import subprocess
import sys
import tempfile
from phase4_io import (ROOT,KIT,FLAGS,check,digest,hashed,read,store,start,location,
                       publish,isolated,reduced_env,fields)
from phase4_guard import kit,preserve,regression,begin

WORK=("resume_case.py","evidence_paths.py")
CODE=(*WORK,"demo_recovery.py","phase4_io.py","phase4_guard.py","tests/test_recovery.py")


def data():
    c=read(KIT/"inputs/common/confirmations.json")
    fields(c,"schema synthetic stage scope known_symbols purposes")
    check(c["synthetic"] is True and c["stage"]=="extended" and set(c["purposes"])=={"M4","N9"},"confirmations")
    folder=KIT/"inputs/4a"
    old=ROOT/"v03h_start"
    seed=read(old/"inputs/initial.json")
    h=read(old/"review/history.json")
    extra=read(old/"review/extra.json")
    for w,rows in c["purposes"].items():
        expected=[(r["id"],r["methods"],r["answer"]) for r in seed["seed"]]
        expected.extend((q,m,h[w][q]) for q,m in seed["probes"].items())
        expected.extend((q,m,a) for (q,m),a in zip(extra["cards"].items(),extra["answers"][w],strict=True))
        check(len(rows)==12 and [(w+"-"+q,m,a) for q,m,a in expected]==
              [(r["id"],r["methods"],r["answer"]) for r in rows],"evidence mismatch")
    cards=read(folder/"legacy.json")["legacy"]
    cases=read(folder/"cases.json")
    events=read(folder/"events.json")
    check(cards==read(old/"final/cards.json")["legacy"] and cases==read(old/"final/cases.json")
          and len(cases["cases"])==20 and c["known_symbols"]==list(seed["symbols"]),"case mismatch")
    return dict(common=c,cards=cards,events=events["streams"]["main"],**cases)


def project(d,w):
    c=d["common"]
    return dict(cards=d["cards"],cases=d["cases"],rule=d["rule"],known_symbols=c["known_symbols"],
                scope=dict(c["scope"],purpose=w),confirmations=c["purposes"][w])


def baseline():
    # The dedicated --verify processes reproduce model replies and evidence on a disposable copy.
    h=ROOT/"results/v03h/live01"
    g=ROOT/"results/v03g/run01"
    pins=read(h/"checksums.json")
    check(all(hashed(h/k)==v for k,v in pins.items()),"old source modified")
    memory=read(h/"memory.json")
    numeric=read(h/"numeric.json")
    raw=read(h/"all-proposals.json")
    logs=read(g/"archive.json")
    for k,batch in raw.items():
        w=k.split("/")[0]
        check(batch==memory["batches"][k] and batch["parent"]==logs["challenge/3/"+w]["head"],"3G parent")
    timeouts={}
    for i in range(1,5):
        attempt=read(h/f"attempt-{i}.json")
        reply=read(h/f"response-{i}.json")["response"]
        check(attempt["sha256"]==reply["request_sha256"],"old request changed")
        if reply.get("error"):
            check(reply["error"]=="TimeoutError" and raw[attempt["key"]]["state"]=="generation_error","failure state")
            timeouts[attempt["key"]]=dict(metrics=None,error=reply["error"],seconds=reply["seconds"])
    m="M4/minus"
    cases=read(ROOT/"results/v02/evaluation.json")["phase3"]["cases"]
    s14=read(ROOT/"results/v03f2/run01/histories.json")["S14"]["history"][-1]["status"]
    return dict(FLAGS,origin=hashed(h/"checksums.json"),source_files=pins,proposals=raw[m],
                first_rejection=memory["stages"][m]["fit"]["first_rejection"],
                valid=len(raw[m]["valid"]),fit=len(memory["stages"][m]["fit"]["remaining"]),
                timeouts=timeouts,m4=numeric[m]["extended"]["rows"],l7=numeric["L7/control"]["extended"]["rows"],
                s14=s14,p_unknown=sorted(r["id"] for r in cases if r["after"]["result"]=="UNKNOWN"))


def inputs():
    return dict(FLAGS,kit=kit(),code={k:hashed(ROOT/k) for k in CODE},python=sys.version.split()[0],
                match3h=dict(confirmations=24,legacy=8,cases=20,
                    cases_bytes_equal=hashed(KIT/"inputs/4a/cases.json")==hashed(ROOT/"v03h_start/final/cases.json"),
                    legacy_bytes_equal=hashed(KIT/"inputs/4a/legacy.json")==hashed(ROOT/"v03h_start/final/cards.json")))


def replay(d,omit_analysis=False):
    predictions,supports,snaps,impact,audit={},{},{},{},{}
    chain={}
    def step(key,purpose,parent=None,event=None,analysis=False):
        prior=chain[parent] if parent else None
        message=dict(job=project(d,purpose),parent=prior,event=event,analysis=analysis)
        result=isolated("resume_case",WORK,message)
        body=result.pop("output")
        chain[key]=body
        state,p=body["state"],body["prediction"]
        rows=p["rows"]
        previous=prior["state"]["head"] if prior else None
        check((state["head"] if analysis else state["previous"])==previous and p["snapshot"]==state["head"],"head mismatch")
        audit[key]=dict(result,disclosed=dict(job=message["job"],analysis=analysis,event=event,
                                            parent=parent,parent_hash=digest(prior)))
        predictions[key]=rows
        supports[key]=dict(paths={k:r["paths"] for k,r in rows.items()},indexes=p["indexes"])
        snaps[key]=dict(FLAGS,parent=parent,start=previous,commit=state["head"],state=state,
                        prediction_id=p["id"],history_only=True)
        impact[key]=p["impact"]
    step("A1","M4")
    if not omit_analysis:step("A2","M4","A1",analysis=True)
    step("A3","M4","A1",d["events"][0])
    step("A4","M4","A3",d["events"][1])
    step("N9","N9")
    snaps["current"]={"M4":snaps["A4"]["commit"],"N9":snaps["N9"]["commit"]}
    return {"predictions.json":predictions,"supports.json":supports,"snapshots.json":snaps,
            "impact.json":impact,"disclosure.json":audit}


def predict_all():
    d=data()
    outputs=replay(d)
    other=replay(d,True)
    for k in ("A3","A4"):
        check(outputs["snapshots.json"][k]==other["snapshots.json"][k],"analysis leakage")
    return dict(outputs,**{"baseline.json":baseline()})


def execute(folder):
    if not folder.exists():
        folder.mkdir(parents=True,exist_ok=False)
        from phase4_guard import exclusive
        exclusive(folder/"original.json",read(ROOT/"results/v04a/run01/original.json"))
        store(folder/"regression.json",regression(folder))
    check(not (folder/"started.json").exists(),"run already reserved")
    proof=preserve(folder)
    check(read(folder/"regression.json")["tests"]==332,"legacy failure")
    cfg=inputs()
    start(folder,"started.json",cfg)
    try:
        results=predict_all()
        check(proof==preserve(folder) and inputs()==cfg,"input drift")
        results.update({"manifest.json":cfg,"preservation.json":proof})
        publish(folder,results,extra=dict(prior={k:hashed(folder/k) for k in
                ("started.json","regression.json","original.json")}))
    except Exception as exc:
        store(folder/"error.json",dict(FLAGS,error=str(exc),metrics=None))
        raise


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--run",required=True)
    parser.add_argument("--replay",action="store_true")
    a=parser.parse_args()
    path=location("v04a",a.run)
    if a.replay:
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            from pathlib import Path
            for k,x in predict_all().items():
                check(store(Path(tmp)/k,x)==hashed(path/k),"replay drift "+k)
            print("4A replay OK")
    else:
        execute(path)
