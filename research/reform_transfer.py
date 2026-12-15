"""Offline shadow transfer. Uses the original 3G BR1 evaluator, without decision authority."""
from pathlib import Path
import sys
if __name__=="__main__":
    sys.path.insert(0,str(Path(__file__).resolve().parent))

from reform_memory import STAGES, FAILED, DENY, check_current, digest, projection, require
from verification import measure


def shadow(key,stage,batch,version,cards,cases,parent):
    require(version["stage"]==stage,"stage mismatch")
    expressions = check_current(version,batch,key,parent,version["head"])
    legacy = projection(expressions,cards["legacy"])
    fresh = projection(expressions,cards["fresh"])
    rule = cases["rule"]
    scope = dict(parent=parent,branch=key+"/"+stage,purpose=key.split("/")[0],
                 rule=digest(rule),revision=rule["revision"],form=rule["scope"],
                 candidate_snapshot=version["head"])
    state = dict(scope=scope,remaining=version["remaining"],transfer=legacy,
                 status=version["status"],**DENY)
    state["head"] = digest(state)
    audit = {c["id"]:measure(c,rule,state,scope,current_head=state["head"]) for c in cases["cases"]}
    values = {k:None if r["pair"][0]=="HOLD" else r["pair"] for k,r in audit.items()}
    return dict(legacy=legacy,fresh=fresh,decisions=values),dict(state=state,rows=audit)


def apply_all(fixed,memory,cards,cases):
    bundle,details = {},{}
    for key,batch in memory["batches"].items():
        if batch["state"] in FAILED:
            require(key!="L7/control","control failed")
            bundle[key] = dict(error=batch["state"])
            continue
        parent = fixed["parent"]["branches"][key.split("/")[0]]["head"]
        entry = dict(expressions=[r["when"] for r in batch["valid"]],stages={})
        details[key] = {}
        for stage in STAGES:
            snapshot = memory["stages"][key][stage]
            entry["stages"][stage],details[key][stage] = shadow(
                key,stage,batch,snapshot,cards,cases,parent)
        bundle[key] = entry
    return bundle,details


def evaluate(folder,verify):
    from reform_memory import remember,read,checksum,save,G,G_PIN,KIT
    fixed,memory = remember(folder,True)
    final = KIT/"final"
    pins = read(G/"checksums.json",G_PIN)
    baseline = read(G/"synthetic_inputs.json",pins["synthetic_inputs.json"])
    cards = read(final/"cards.json","890e6d43901322f88c3b69118be6f03a8f1f26dcc9672f7d2d1fc1acdc00d29c")
    cases = read(final/"cases.json","0f7048495a68a5e751ce653fe7d74885a8faa132ddd46d6031a10e74877dd7d2")
    require(all(cases[k]==baseline[k] for k in ("rule","cases")),"changed BR1")
    old = read(G/"archive_inputs.json",pins["archive_inputs.json"])
    require(all(old["cards"][k]==v for k,v in cards["legacy"].items()),"changed cards")
    bundle,details = apply_all(fixed,memory,cards,cases)
    prior = read(G/"predictions.json",pins["predictions.json"])["challenge/3/L7"]
    for s in STAGES:
        stage = bundle["L7/control"]["stages"][s]
        require(stage["legacy"]==prior["transfer"] and
                all(details["L7/control"][s]["rows"][k]["pair"]==v
                    for k,v in prior["decisions"].items()),"L7 changed")
    for k,obj in (("bundle.json",bundle),("numeric.json",details)):
        if verify:
            require(read(folder/k)==obj,"changed output")
        else:
            save(folder/k,obj)
    seal = dict(memory=checksum(folder/"memory-seal.json"),code=checksum(Path(__file__)),
                inputs={k:checksum(final/k) for k in ("cards.json","cases.json")},
                files={k:checksum(folder/k) for k in ("bundle.json","numeric.json")},**DENY)
    if verify:
        require(read(folder/"transfer-seal.json")==seal,"changed transfer")
    else:
        save(folder/"transfer-seal.json",seal)


if __name__=="__main__":
    from reform_memory import BASE
    require(sys.argv[1:] in (["--seal"],["--verify"]),"explicit mode required")
    for name in ("mock01","live01"):
        evaluate(BASE/name,sys.argv[1]=="--verify")
        print(name,"transfer and protected L7 checked")

