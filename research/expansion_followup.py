"""Post-hoc ID-only replay. No generation, extraction, model lookup or grading."""
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parent
if __name__=="__main__":
    sys.path.insert(0,str(ROOT))

from expansion_run import (DEST, HASHES, KIT, LIVE, TRANSPORT, Trial, checksum, config,
                           decode, digest, encode, invoke, locked, parse_fact,
                           projected, prompt, proposals, qualify, require, reserve,
                           review, save, unpack, wire)
from expansion import matrix

OUT = DEST/"followup01"
SOURCE = "c86e702896ddfa27aff7e9a2e882b3c867312e6af8203d820329c9aca6e48a21"
source_sha = "738edaf8882ed35a8e3f917838d6fe36b6ce8b704cad563a8bad1a550152d473"
MOCK = "0a507b4fe055b9c2321d8288388c9e11c2d85192a337cd98876e1d511b1268e8"
MAPPER = ROOT/"v03f3_followup/mapping.py"
MAP_SHA = "7c1f97c846e9c9b35d49daa15a6f58422e4b46a899c8ac7839fd4a7842fc94d2"
require(checksum(MAPPER)==MAP_SHA,"mapping changed")
from v03f3_followup.mapping import project, verify


def source_input(name):
    k = "inputs/"+name+".json"
    return locked(KIT/k,HASHES[k])


def original():
    record = locked(LIVE/"response-01.json",source_sha)
    return unpack(record["response"])


def archive():
    seals = locked(LIVE/"checksums.json",SOURCE)
    def get(name):
        return locked(LIVE/name,seals[name])
    meta = get("manifest.json")
    require(meta["mode"]=="live" and meta["inference_count"]==meta["requests"]==19
            and meta["status"]=="finished" and get("config.json")==config()
            and get("models.json")["confirmed"],"wrong parent")
    require(all(checksum(LIVE/k)==h for k,h in seals.items()),"parent changed")
    facts = get("bundle.json")["facts"]
    notes = source_input("notes")
    require(len(notes)==len(facts)==18,"unexpected observations")
    for n in range(1,20):
        task = (dict(kind="generate",seed=source_input("seed")) if n==1 else
                dict(kind="extract",note=notes[n-2]))
        attempt = get(f"attempt-{n:02}.json")
        response = get(f"response-{n:02}.json")
        event = response["response"]
        body = prompt(task)
        require(attempt==reserve(n,task["kind"],body) and response["prompt"]==body
                and attempt["sha256"]==event["request_sha256"] and event["model"]==wire.MODEL
                and event["http"]==200 and response["files"]==sorted(TRANSPORT),"parent mismatch")
        if n>1:
            note = task["note"]
            require(parse_fact(event,note)[0]==facts[note["id"]],"saved fact mismatch")
    require(not get("bundle.json")["old"] and not get("bundle.json")["new"]
            and facts["h6"]["status"]=="partial","unexpected baseline")
    return dict(facts=facts,parent=seals["manifest.json"],bundle_sha256=seals["bundle.json"],
                body=get("response-01.json")["response"]["body"])


def budget(used):
    mock = DEST/"mock01"
    files = locked(mock/"checksums.json",MOCK)
    meta = locked(mock/"manifest.json",files["manifest.json"])
    require(meta["mode"]=="mock" and meta["inference_count"]==0,"unexpected mock")
    expected = {LIVE/f"attempt-{n:02}.json" for n in range(1,20)}
    expected.update(mock/k for k in files if k.startswith("attempt-"))
    expected.update(OUT/f"attempt-{n}.json" for n in range(20,used+1))
    require(set(DEST.rglob("attempt-*.json"))==expected and
            set(DEST.iterdir())<={mock,LIVE,OUT},"unknown trial or reservation")


def aliases(decoded,sha):
    proposals(decoded)  # Original envelope/count/duplicate checks.
    rules,mapping = project(decoded,sha)
    verify(decoded,sha,rules,mapping)
    require(proposals(dict(hypotheses=rules))["rules"]==rules,"invalid after projection")
    require(all(dict(row,id=r["id"])==r for row,r in zip(decoded["hypotheses"],rules)),
            "rule or falsifier changed")
    return dict(rules=rules,mapping=mapping)


def prepare(a):
    p = aliases(original(),source_sha)
    require(len(p["rules"])==3,"unexpected count")
    ids = {b["local_id"]:digest([a["parent"],source_input("seed")["task"],b["binding_sha256"]])
           for b in p["mapping"]["bindings"]}
    return dict(p,persistent=ids,parent=a["parent"],body_sha256=sha256(a["body"].encode()).hexdigest(),
                facts_sha256=digest(a["facts"]),bundle_sha256=a["bundle_sha256"])


def make_task(stage,rules):
    seed,probes = source_input("seed"),source_input("probes")
    symbols = {**seed["symbols"],**probes["symbols"]}
    if stage=="old":
        cards = {r["id"]:r["methods"] for r in seed["records"]}
        cards.update(probes["cards"])
    else:
        require(stage=="new","prediction stages only")
        extra = source_input("new_cards")
        symbols.update(extra["symbols"])
        cards = extra["cards"]
    require(len(cards)==8 and rules,"invalid prediction request")
    return projected(seed["task"],symbols,rules,cards)


def reservation(used,stage,body):
    require((used,stage) in ((19,"old"),(20,"new")),"unexpected stage or budget")
    return reserve(used+1,stage,body)


def preflight():
    require(OUT.resolve()==OUT and not OUT.exists(),"one exclusive attempt only")
    budget(19)
    p = prepare(archive())
    return dict(parent=SOURCE,mapping=MAP_SHA,runner=checksum(Path(__file__)),prior=19,
                stages=["old","new"],limit=21,retries=0,config=config(),
                first=reservation(19,"old",prompt(make_task("old",p["rules"]))))


def check_record(record,task,slot):
    event = record["response"]
    require(record["prompt"]==prompt(task) and record["files"]==sorted(TRANSPORT)
            and slot["sha256"]==event["request_sha256"],"transport audit failed")
    require(not event.get("error") and event["model"]==wire.MODEL and event["http"]==200,
            "connection or model failure")
    return matrix(unpack(event),task["rules"],task["cards"])


def send(t,stage,rules):
    task = make_task(stage,rules)
    used = 19+t.count
    slot = reservation(used,stage,prompt(task))
    cfg = t.get("config")
    require(t.folder==OUT and t.cfg==config()==cfg["config"]
            and checksum(Path(__file__))==cfg["runner"] and checksum(MAPPER)==MAP_SHA
            and prepare(archive())==t.get("mapping"),"source drift")
    if stage=="old":
        require(slot==cfg["first"] and rules==t.get("mapping")["rules"],"wrong initial batch")
    else:
        fit = t.get("qualification")
        require(rules==[r for r in t.get("mapping")["rules"] if r["id"] in fit["start"]],
                "transfer subset or order changed")
    budget(used)
    n = slot["index"]
    t.put(f"attempt-{n}",slot)
    t.count += 1
    record = invoke("live",dict(task=task,sha256=slot["sha256"]),cfg=t.cfg)
    t.put(f"response-{n}",record)
    result = check_record(record,task,slot)
    print(n,stage,len(result),record["response"]["seconds"],flush=True)
    return result


def run_review():
    """Separate non-inference process, sees sealed candidates and selected replies only."""
    t = Trial(OUT,"live")
    t.hashes = decode(sys.stdin.buffer.read().decode())
    frozen,fit = t.get("frozen"),t.get("qualification")
    require(fit==qualify(frozen["old"],frozen["targets"],frozen["probes"]),"fit changed")
    plan,initial = review(t,frozen,fit)
    t.put("plan",plan)
    sys.stdout.buffer.write(encode(dict(hashes=t.hashes,initial=initial)))


def measure(t,a):
    t.put("mapping",prepare(a))
    rules = t.get("mapping")["rules"]
    old = send(t,"old",rules)
    seed,probes = source_input("seed"),source_input("probes")
    targets = {r["id"]:r["answer"] for r in seed["records"]}
    frozen = dict(old=old,rules=rules,targets=targets,probes=probes["cards"],seed=seed,
                  parent=a["parent"],mapping_sha256=t.hashes["mapping"])
    t.put("frozen",frozen)
    t.put("qualification",qualify(old,targets,probes["cards"]))
    proc = subprocess.run([sys.executable,"-I","-B","-S","-X","utf8",__file__,"--j2"],
                          input=encode(t.hashes),capture_output=True,timeout=60)
    require(proc.returncode==0,proc.stderr.decode())
    result = decode(proc.stdout.decode())
    t.hashes.update(result["hashes"])
    plan = t.get("plan")
    new = send(t,"new",result["initial"]) if plan["start"] else {}
    bundle = dict(old=old,new=new,plan=plan,facts=a["facts"])
    t.put("bundle",bundle)
    task = make_task("old",rules)
    extra = source_input("new_cards")
    data = dict(bundle=bundle,symbols={**task["symbols"],**extra["symbols"]},
                cards={**task["cards"],**extra["cards"]})
    t.put("outputs",invoke("compare",data,cfg=t.cfg))


def execute():
    cfg = preflight()
    OUT.mkdir(exist_ok=False)
    t = Trial(OUT,"live")
    t.put("config",cfg)
    start = perf_counter()
    state = dict(status="error",score=None)
    try:
        measure(t,archive())
        for k in t.hashes:
            t.get(k)
        state = dict(status="sealed")
    except Exception as exc:
        state["error"] = str(exc)
        raise
    finally:
        save(OUT/"manifest.json",dict(state,files=t.hashes,inference_count=t.count,
                                     total=19+t.count,elapsed=round(perf_counter()-start,5)))


if __name__=="__main__":
    if sys.argv[1:]==["--preflight"]:
        print(preflight()["first"])
    elif sys.argv[1:]==["--j2"]:
        run_review()
    elif sys.argv[1:]==["--predict"]:
        execute()
    else:
        raise SystemExit("explicit mode required")
