"""Offline post-seal verification. Never imported by the prediction controller."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import sys

ROOT = Path(__file__).resolve().parent
if __name__=="__main__":
    sys.path.insert(0,str(ROOT))

from expansion_followup import (OUT, Trial, archive, budget, check_record, checksum, config,
                                digest, invoke, make_task, prepare, prompt, qualify,
                                require, reservation, review, source_input)
from expansion_run import grade, save


def audit():
    meta = json.loads((OUT/"manifest.json").read_bytes())
    require(meta["status"]=="sealed" and meta["total"]==19+meta["inference_count"]<=21,
            "not sealed or wrong budget")
    budget(meta["total"])
    t = Trial(OUT,"live")
    t.hashes = dict(meta["files"])
    for k in t.hashes:
        t.get(k)
    cfg = t.get("config")
    require(cfg["config"]==config() and cfg["runner"]==checksum(ROOT/"expansion_followup.py"),
            "changed protocol")
    parent = archive()
    mapping = prepare(parent)
    require(t.get("mapping")==mapping,"rules changed")
    rules = mapping["rules"]
    def replay(n,stage,rows):
        task = make_task(stage,rows)
        slot = reservation(n-1,stage,prompt(task))
        require(slot==t.get(f"attempt-{n}"),"unexpected outgoing packet")
        return check_record(t.get(f"response-{n}"),task,slot)

    old = replay(20,"old",rules)
    seed,probes = source_input("seed"),source_input("probes")
    targets = {r["id"]:r["answer"] for r in seed["records"]}
    fit = qualify(old,targets,probes["cards"])
    frozen = dict(old=old,rules=rules,targets=targets,probes=probes["cards"],seed=seed,
                  parent=parent["parent"],mapping_sha256=t.hashes["mapping"])
    require(t.get("frozen")==frozen and fit==t.get("qualification"),"qualification mismatch")
    with TemporaryDirectory(dir=ROOT) as tmp:
        fresh = Trial(Path(tmp),"live")
        plan,initial = review(fresh,frozen,fit)
        require(plan==t.get("plan") and fresh.get("memory")==t.get("memory")
                and fresh.get("restored")==t.get("restored"),"changed history")
    new = replay(21,"new",initial) if initial else {}
    require(meta["total"]==20+bool(initial),"unexpected second session")
    bundle = dict(old=old,new=new,plan=plan,facts=parent["facts"])
    require(t.get("bundle")==bundle,"bundle or saved facts mismatch")
    old_task = make_task("old",rules)
    extra = source_input("new_cards")
    data = dict(bundle=bundle,symbols={**old_task["symbols"],**extra["symbols"]},
                cards={**old_task["cards"],**extra["cards"]})
    require(invoke("compare",data,cfg=t.cfg)==t.get("outputs"),"shadow output mismatch")
    result = grade(t)
    audit_record = dict(manifest_sha256=checksum(OUT/"manifest.json"),replayed=meta["inference_count"],
                        inferences=0,restored=True,original_facts_matched=len(bundle["facts"]),
                        facts_sha256=digest(bundle["facts"]),independent_outputs_matched=True)
    return result,audit_record


if __name__=="__main__":
    scores,record = audit()
    for name,value in [("scores",scores),("audit",record)]:
        path = OUT/(name+".json")
        if sys.argv[1:]==["--save"]:
            save(path,value)
        else:
            require(json.loads(path.read_bytes())==value,"changed "+name)
    print(record)
