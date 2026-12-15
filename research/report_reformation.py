"""3H offline analysis. No calls to prediction code or the model."""
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
if __name__=="__main__":
    sys.path.insert(0,str(ROOT))
from reformation import revision, require, digest, check_current
from demo_scope import read, checksum, save

KIT = ROOT/"v03h_start"
BASE = ROOT/"results/v03h"
G = ROOT/"results/v03g/run01"


def labels(values,truth):
    return {k:("hold" if values[k] is None or values[k]=="hold"
               else "correct" if values[k]==v else "wrong") for k,v in truth.items()}


def delta(a,b):
    return {x+"_to_"+y:sorted(k for k in a if a[k]==x and b[k]==y)
            for x in ("hold","correct","wrong") for y in ("hold","correct","wrong") if x!=y}


def score(folder):
    sealed = read(folder/"transfer-seal.json")
    for k,h in sealed["files"].items():
        require(checksum(folder/k)==h,"prior outputs changed")
    grade = json.loads(subprocess.check_output([sys.executable,"-E","-s","-S","-B","-X","utf8",
                       "score.py",str(folder/"bundle.json")],cwd=KIT))
    gold = read(KIT/"scoring/key.json")
    cases = read(KIT/"final/cases.json")["cases"]
    bundle,memory = read(folder/"bundle.json"),read(folder/"memory.json")
    prior = read(G/"predictions.json")
    summary,withdrawal = {},{}
    for key,res in grade.items():
        batch = memory["batches"][key]
        world = key.split("/")[0]
        target = gold["truth"][world]
        expected = {c["id"]:gold["numeric"][c["id"]] if target["legacy"][c["card"]]=="include" else None
                    for c in cases}
        def describe(eligibility,decisions):
            return dict(legacy=labels(eligibility,target["legacy"]),numeric=labels(decisions,expected))
        references = {}
        for policy in ("split/2","challenge/3"):
            old = prior[policy+"/"+world]
            refs = {k:None if v[0]=="HOLD" else v for k,v in old["decisions"].items()}
            references[policy] = describe(old["transfer"],refs)
        detail = dict(state=batch["state"],raw=batch["raw"],valid=len(batch["valid"]) if batch["raw"] is not None else None,
                      isolated=batch["invalid"],baselines=references,stages=None,metrics=res)
        summary[key] = detail
        if "error" in res:
            detail.update(failure=batch.get("error"),metrics=None)
            continue
        detail["stages"] = {}
        for stage in ("fit","verified","extended"):
            snap = memory["stages"][key][stage]
            require(len(snap["remaining"])==res[stage]["survivors"],"survivor mismatch")
            s = bundle[key]["stages"][stage]
            outs = describe(s["legacy"],s["decisions"])
            outs["fresh"] = labels(s["fresh"],target["fresh"])
            counts = {k:list(s["legacy"].values()).count(k) for k in ("include","exclude","hold")}
            changes = {k:{x:delta(v,outs[x]) for x,v in old.items()} for k,old in references.items()}
            require(all(s["decisions"][c["id"]] is None for c in cases if gold["numeric"][c["id"]] is None),
                    "invalid measurement used")
            detail["stages"][stage] = dict(outputs=outs,legacy_votes=counts,changes=changes)
            references = {**references,"previous":outs}
        if key!="L7/control":
            target_id = snap["generated_from"][-1]
            changed = revision(batch,snap["records"],snap["generated_from"],"extended",snap["head"],target_id)
            require(changed["status"]=="invalidated","revocation failed")
            try:
                check_current(changed,batch,key,batch["parent"],changed["head"])
            except ValueError:
                withdrawal[key] = changed
            else:
                raise ValueError("withdrawn dependency accepted")
    return grade,dict(arms=summary,withdraw_generation_input=withdrawal,
                      scorer_sha256=checksum(KIT/"score.py"),key_sha256=checksum(KIT/"scoring/key.json"),
                      transfer_sha256=checksum(folder/"transfer-seal.json"),can_publish=False,can_decide=False)


if __name__=="__main__":
    require(sys.argv[1:] in (["--save"],["--verify"]),"explicit mode required")
    for name in ("mock01","live01"):
        folder = BASE/name
        grade,analysis = score(folder)
        for filename,data in [("scores.json",grade),("analysis.json",analysis)]:
            if sys.argv[1:]==["--save"]:
                save(folder/filename,data)
            else:
                require(read(folder/filename)==data,"score mismatch")
        print(name,{k:r.get("extended",r) for k,r in grade.items()})
