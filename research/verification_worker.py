"""Runs only in an isolated temporary directory. No labels or stored histories."""
from itertools import permutations
import json
from pathlib import Path
import sys

if __name__=="__main__":
    sys.path.insert(0,str(Path.cwd()))

from expansion import decide, digest, match_card, require
from verification import POLICIES, measure, scope_for, trace


def ask(world,q):
    print(json.dumps([world,q]),flush=True)
    return json.loads(input())


def write(name,obj):
    with Path(name+".json").open("x",encoding="utf8") as f:
        json.dump(obj,f,ensure_ascii=False,sort_keys=True,allow_nan=False,separators=(",",":"))


def observations(data,ids):
    votes = {h:dict(row,**data["pool"]["transfer"][h]) for h,row in data["old"].items()}
    out = {}
    for k,row in data["facts"].items():
        card = match_card(row,data["symbols"],data["cards"])
        out[k] = "error" if row["status"]=="error" else decide(votes,ids,card)
    return out


def main(mode):
    source = json.loads(Path("input.json").read_bytes())
    pool = source["pool"]
    worlds,patterns = json.loads(input())
    parent = digest(source)
    rule = source.get("rule",dict(scope="recordability",revision=parent))
    orders = list(permutations(sorted(pool["probes"]))) if mode=="stress" else [None]
    modes = [("split",2)] if mode=="baseline" else [(m,b) for m in POLICIES for b in range(5)]
    history,short,numeric,stress = {},{},{},[]
    for order in orders:
        series = {}
        for m,b in modes:
            for w in worlds+patterns:
                key = f"{m}/{b}/{w}"
                scope = scope_for(pool,w,rule,parent,key if order is None else digest([key,order]))
                s = trace(pool,m,b,scope,lambda q:ask(w,q),order)
                if mode=="stress":
                    series[key] = dict(log=s["log"],remaining=s["remaining"],head=s["head"])
                    continue
                if mode=="synthetic":
                    head = s["head"]
                    rows = {c["id"]:measure(c,rule,s,scope,current_head=head) for c in source["cases"]}
                    numeric[key] = rows
                    short[key] = {k:s[k] for k in ("log","remaining","transfer")}
                    short[key]["decisions"] = {k:r["pair"] for k,r in rows.items()}
                else:
                    s = dict(s,observations=observations(source,s["remaining"]))
                history[key] = s
        if mode=="stress":
            stress.append(dict(priority=order,trials=series))
    if mode=="stress":
        write("enumerated",stress)
    else:
        write(mode,history)
    if mode=="synthetic":
        write("predictions",short)
        write("numeric",numeric)


if __name__=="__main__":
    require(sorted(p.name for p in Path.cwd().iterdir())==sorted(sys.argv[2:]),"isolation failure")
    main(sys.argv[1])
