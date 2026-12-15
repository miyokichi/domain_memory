"""Offline stage transitions on frozen proposals, including withdrawal on copies."""
from pathlib import Path
import sys
if __name__=="__main__":
    sys.path.insert(0,str(Path(__file__).resolve().parent))

from reformation import (DENY, FAILED, check_current, consensus, digest, require, revision,
                         validate, vote)
from reform_generation import (BASE, G, G_PIN, KIT, INPUT_PIN, checksum, isolated, read,
                               save, verify_generation)

STAGES = ("fit","verified","extended")


def control():
    pins = read(G/"checksums.json",G_PIN)
    data = read(G/"archive_inputs.json",pins["archive_inputs.json"])
    parent = read(G/"archive.json",pins["archive.json"])["challenge/3/L7"]
    require(parent["remaining"]==["H02"],"protected control changed")
    expr = ["any",["size","eq",0],["has","B"]]
    validate(expr,"BTD")
    old = {**data["old"]["H02"],**data["pool"]["transfer"]["H02"]}
    require(len(old)==16 and all(vote(expr,data["cards"][k])==v for k,v in old.items()),
            "control differs from previous votes")
    saved = next(r for r in data["mapping"]["rules"] if r["id"]=="H02")
    item = dict(saved,when=expr,uid=data["mapping"]["persistent"]["H02"])
    return dict(key="L7/control",parent=parent["head"],source=pins["archive_inputs.json"],
                raw=None,valid=[item],invalid=[],state="control",**DENY)


def projection(exprs,cards):
    return {q:consensus(exprs,methods) for q,methods in cards.items()}


def next_stage(batch,stages,name,extra,used):
    index = len(stages)
    require(name==STAGES[index],"stage order")
    prior = stages[STAGES[index-1]] if index else None
    records = (prior["records"] if prior else [])+extra
    stages[name] = revision(batch,records,used,name,prior["head"] if prior else batch["parent"])


def withdraw_tests(batch,stages):
    final = stages["extended"]
    before = digest(stages)
    trigger = stages["fit"]["records"][-1]["id"]
    last = final["records"][-1]["id"]
    result = {}
    for kind,target in [("trigger",trigger),("validation",last)]:
        copy = revision(batch,final["records"],final["generated_from"],"extended",final["head"],target)
        require(copy["head"]!=final["head"],"withdrawal did not advance head")
        require((copy["status"]=="invalidated")==(target in final["generated_from"]),
                "incorrect dependency invalidation")
        try:
            check_current(final,batch,batch["key"],batch["parent"],copy["head"])
        except ValueError:
            pass
        else:
            raise ValueError("stale snapshot accepted")
        result[kind] = copy
    require(before==digest(stages),"historical state changed")
    return result


def history(fixed):
    parent = fixed["parent"]
    initial = read(KIT/"inputs/initial.json",INPUT_PIN)
    additional = {}
    for w,branch in parent["branches"].items():
        old = []
        for q,methods in initial["probes"].items():
            if q in branch["order"]:
                continue
            event = isolated("history",dict(world=w,q=q),fixed["cfg"])
            require(event["source"]==parent["history"],"changed evidence")
            old.append(dict(id=q,methods=methods,answer=event["answer"],
                            ref=f"review/history.json#/{w}/{q}",source=event["source"]))
        additional[w] = old
    return additional


def start(fixed,batches):
    stages,used = {},{}
    for key,batch in batches.items():
        world,arm = key.split("/")
        branch = fixed["parent"]["branches"][world]
        require(batch["parent"]==branch["head"] and key==batch["key"],"wrong version")
        records = branch["records"]
        selection = [] if arm=="control" else records[:-1] if arm=="minus" else records
        used[key] = [r["id"] for r in selection]
        stages[key] = {}
        next_stage(batch,stages[key],"fit",records,used[key])
    return stages,used


def frozen_generation(folder):
    from reform_remaining import restored, LIVE
    complete = folder/"all-generation.json"
    if folder==LIVE and (folder/"pending.json").exists():
        require(complete.exists(),"generation still running")
    fixed,batches = restored(folder)
    stamp = checksum(complete if complete.exists() else folder/"generation.json")
    batches["L7/control"] = control()
    return fixed,batches,stamp


def remember(folder,verify=False):
    fixed,batches,stamp = frozen_generation(folder)
    stages,used = start(fixed,batches)
    later = history(fixed)
    for key,batch in batches.items():
        world = key.split("/")[0]
        next_stage(batch,stages[key],"verified",later[world],used[key])
    extra,extra_hash = additional()
    withdrawn = {}
    for key,batch in batches.items():
        world = key.split("/")[0]
        next_stage(batch,stages[key],"extended",extra.get(world,[]),used[key])
        if key!="L7/control" and batch["state"] not in FAILED:
            withdrawn[key] = withdraw_tests(batch,stages[key])
        if key=="L7/control":
            require(all(s["remaining"]==["H02"] for s in stages[key].values()),"invalid L7")
    memory = dict(generation=stamp,source_extra=extra_hash,batches=batches,stages=stages,
                  historical_only=True,**DENY)
    artifacts = {"memory.json":memory,"withdrawals.json":withdrawn}
    for name,obj in artifacts.items():
        if verify:
            require(read(folder/name)==obj,"replay changed: "+name)
        else:
            save(folder/name,obj)
    seal = dict(files={k:checksum(folder/k) for k in artifacts},generation=stamp,
                memory_code=checksum(Path(__file__)),**DENY)
    if verify:
        require(read(folder/"memory-seal.json")==seal,"memory drift")
    else:
        save(folder/"memory-seal.json",seal)
    return fixed,memory


def additional():
    pin = "767adae28dea30e51478b5fa42332db6ee3eeef55ca2a69dff699197a52837e0"
    source = read(KIT/"review/extra.json",pin)
    ids = ["r1","r2","r3","r4"]
    require(list(source["cards"])==ids and set(source["answers"])=={"M4","N9"},"extra source")
    return {w:[dict(id=q,methods=source["cards"][q],answer=a,ref=f"review/extra.json#/{w}/{q}",
                    source=pin) for q,a in zip(ids,answers,strict=True)]
            for w,answers in source["answers"].items()},pin


if __name__=="__main__":
    require(sys.argv[1:] in (["--seal"],["--verify"]),"explicit mode required")
    for name in ("mock01","live01"):
        _,mem = remember(BASE/name,sys.argv[1]=="--verify")
        print(name,{k:[s["remaining"] for s in t.values()] for k,t in mem["stages"].items()})



