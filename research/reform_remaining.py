"""Append only the two never-sent, precommitted conditions after the 2nd response timed out."""
from pathlib import Path
import sys
if __name__=="__main__":
    sys.path.insert(0,str(Path(__file__).resolve().parent))

from reform_generation import (BASE, ORDER, checksum, isolated, read, reproduce, require,
                               save, setup, tasks, ticket, verify_generation, wire)

PARTIAL = "716d86fc7dd69e28205762e24e534e49b559528be39ad1ac8c57c9df36c00e3a"
LIVE = BASE/"live01"


def fixed_partial():
    meta = read(LIVE/"generation.json",PARTIAL)
    require(meta["mode"]=="live" and meta["requests"]==2 and meta["stop"]=="TimeoutError",
            "wrong partial run")
    fixed,batches = verify_generation(LIVE)
    check = read(LIVE/"models.json")
    require(check["confirmed"] and check["http"]==200 and check["model"]==wire.MODEL and
            read(LIVE/"response-2.json")["response"]["error"]=="TimeoutError","unverified")
    for i in (3,4):
        slot = fixed["slots"][i-1]
        key = ORDER[i-1]
        require(slot==ticket(i,key,tasks(fixed["parent"])[key]) and
                batches[key]["source"]=="unavailable","condition not pending")
    return fixed,batches


def unused(i):
    require(i in (3,4) and set(BASE.rglob("attempt-*.json"))==
            {BASE/"mock01"/f"attempt-{n}.json" for n in range(1,5)} |
            {LIVE/f"attempt-{n}.json" for n in range(1,i)},"already consumed or wrong order")
    require(not (LIVE/f"response-{i}.json").exists(),"previous response")


def append_once():
    fixed,batches = fixed_partial()
    unused(3)
    save(LIVE/"pending.json",dict(parent=PARTIAL,slots=fixed["slots"][2:],code=checksum(Path(__file__))))
    for i in (3,4):
        unused(i)
        slot = fixed["slots"][i-1]
        key = slot["key"]
        data = fixed["jobs"][key]
        require(setup()==fixed["cfg"] and ticket(i,key,data)==slot,"drift")
        save(LIVE/f"attempt-{i}.json",slot)
        record = isolated("generate",dict(data=data,sha256=slot["sha256"]),fixed["cfg"])
        save(LIVE/f"response-{i}.json",record)
        batches[key] = reproduce(slot,record,fixed,"live")
        print(i,key,batches[key]["state"],record["response"].get("seconds"),flush=True)
        if record["response"].get("error") not in (None,"TimeoutError"):
            break
    save(LIVE/"all-proposals.json",batches)
    paths = [p for p in LIVE.glob("*.json")]
    save(LIVE/"all-generation.json",dict(files={p.name:checksum(p) for p in paths},
         requests=len(list(LIVE.glob("attempt-*.json"))),model_checks=1,retries=0))


def restored(folder):
    if folder!=LIVE or not (folder/"all-generation.json").exists():
        return verify_generation(folder)
    fixed,batches = fixed_partial()
    meta = read(folder/"all-generation.json")
    for k,h in meta["files"].items():
        require(checksum(folder/k)==h,"changed "+k)
    require(meta["requests"] in (3,4),"bad count")
    for i in range(3,meta["requests"]+1):
        slot = fixed["slots"][i-1]
        require(read(folder/f"attempt-{i}.json")==slot,"wrong slot")
        batches[slot["key"]] = reproduce(slot,read(folder/f"response-{i}.json"),fixed,"live")
    require(batches==read(folder/"all-proposals.json"),"changed proposals")
    return fixed,batches


if __name__=="__main__":
    if sys.argv[1:]==["--check"]:
        fixed_partial()
        unused(3)
        print("Only slots 3 and 4 are still unused, with identical precommitted request hashes.")
    elif sys.argv[1:]==["--only-unsent"]:
        append_once()
    else:
        raise SystemExit("explicit mode required")
