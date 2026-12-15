"""3H generation-only controller. No final inputs, extra reviews or grading code."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

ROOT = Path(__file__).resolve().parent
if __name__=="__main__":
    sys.path.insert(0,str(ROOT))

from discovery_trial import encode, require
from expansion import digest
from reformation import allowed, collect
from verification import trace
import live3f_wire as wire

KIT = ROOT/"v03h_start"
G = ROOT/"results/v03g/run01"
BASE = ROOT/"results/v03h"
ORDER = ("M4/minus","N9/full","N9/minus","M4/full")
G_PIN = "b05c3cde3bdb8aa2ed2ab896b7bddd11572c6ff547dff6dabc5d9c863692b82f"
INPUT_PIN = "8125188244855f48f607ca9bd578356343d5158b2b523704a3d6fb912f984271"
PROMPT_PIN = "16df6a89f09560318574c8a376eb4fb9a45d0b460653ba08287e920b160df0bf"
FILES = ("prompt.py","live3f_wire.py","reform_session.py")


def checksum(p):
    return sha256(p.read_bytes()).hexdigest()


def save(p,value):
    raw = encode(value)+b"\n"
    with p.open("xb") as f:
        f.write(raw)
    return sha256(raw).hexdigest()


def read(p,expected=None):
    raw = p.read_bytes()
    require(expected is None or sha256(raw).hexdigest()==expected,"changed "+p.name)
    return json.loads(raw)


require(checksum(KIT/"prompt.py")==PROMPT_PIN,"prompt changed")
from v03h_start.prompt import build


def setup():
    prior = read(wire.OUT/"models.json","032393208f490f35d4b32d7db223d4b17f3a54831d0d32e27b5611a8d1d1ee4f")
    require(prior["confirmed"] and prior["http"]==200 and
            (wire.HOST,wire.PORT,wire.MODEL,checksum(ROOT/"live3f_wire.py"))==
            (prior["host"],prior["port"],prior["model"],prior["transport"]),"client changed")
    sources = (*FILES[1:],"discovery_trial.py","expansion.py","verification.py","reformation.py",
               "reform_generation.py","concept_scope.py","semantic_proposal.py","semantic_transfer.py","context_diff.py")
    code = {name:checksum(ROOT/name) for name in sources}
    code["prompt.py"] = checksum(KIT/"prompt.py")
    require(code["prompt.py"]==PROMPT_PIN,"changed prompt")
    return dict(code=code,parent=G_PIN,initial=INPUT_PIN,model=wire.MODEL,temperature=0,
                order=list(ORDER),limit=4,retries=0)


def isolated(action,job,cfg):
    with TemporaryDirectory(dir=ROOT) as tmp:
        work = Path(tmp)
        for name in (("reform_session.py",) if action=="history" else FILES):
            source = KIT/name if name=="prompt.py" else ROOT/name
            raw = source.read_bytes()
            require(sha256(raw).hexdigest()==cfg["code"][name],"staging change")
            (work/name).write_bytes(raw)
        if action=="history":
            (work/"history.json").write_bytes((KIT/"review/history.json").read_bytes())
        env = {k:v for k,v in os.environ.items() if k.upper() in ("SYSTEMROOT","WINDIR")}
        env.update(TEMP=tmp,TMP=tmp,HOME=tmp,USERPROFILE=tmp,TMPDIR=tmp)
        proc = subprocess.run([sys.executable,"-I","-B","-S","-X","utf8","reform_session.py",action],
                              cwd=work,env=env,input=encode(job),capture_output=True,timeout=330)
        require(proc.returncode==0,"isolated process failed")
        return json.loads(proc.stdout)


def restore_parent(cfg):
    seals = read(G/"checksums.json",G_PIN)
    data = read(G/"archive_inputs.json",seals["archive_inputs.json"])
    saved = read(G/"archive.json",seals["archive.json"])
    synthetic = read(G/"synthetic.json",seals["synthetic.json"])
    initial = read(KIT/"inputs/initial.json",INPUT_PIN)
    rules = data["mapping"]["rules"]
    origin = ROOT/"results/v03f3/followup01"
    pins = read(origin/"checksums.json",data["source"])
    require(data["mapping"]==read(origin/"mapping.json",pins["mapping.json"]) and
            initial["seed"]==read(origin/"frozen.json",pins["frozen.json"])["seed"]["records"]
            and data["pool"]["probes"]==initial["probes"],"parent sources changed")
    history_hash = checksum(KIT/"review/history.json")
    branches = {}
    for w,asked in initial["challenge3"].items():
        key = "challenge/3/"+w
        row = saved[key]
        require(row["scope"]["parent"]==digest(data) and row["scope"]["branch"]==key
                and row["scope"]["purpose"]==w,"stale scope")
        def answer(q):
            require(q==asked[len(order)],"incorrect acquisition order")
            received = isolated("history",dict(world=w,q=q),cfg)
            require(received["source"]==history_hash,"source changed")
            order.append(q)
            return received["answer"]
        order = []
        replay = trace(data["pool"],"challenge",3,row["scope"],answer)
        require(order==asked and replay=={k:v for k,v in row.items() if k!="observations"}
                and replay["log"]==synthetic[key]["log"],"evidence replay mismatch")
        if w=="L7":
            require(replay["remaining"]==["H02"] and replay["status"]=="candidate_only","control changed")
        else:
            require(allowed(replay,digest(data)) and replay["log"][-2]["remaining"],"not a new gap")
        records = [dict(id=r["id"],methods=r["methods"],answer=r["answer"],ref=r["source"])
                   for r in initial["seed"]]
        for e in replay["events"]:
            records.append(dict(id=e["id"],q=e["q"],methods=initial["probes"][e["q"]],
                                answer=e["answer"],ref=e["ref"]))
        branches[w] = dict(records=records,head=replay["head"],remaining=replay["remaining"],
                           status=replay["status"],scope=replay["scope"],order=order)
    return dict(branches=branches,symbols=initial["symbols"],history=history_hash,
                old_rules=[r["rule"] for r in rules],mapping_sha256=pins["mapping.json"],parent=G_PIN)


def tasks(parent):
    jobs = {}
    for key,n in zip(ORDER,[5,7,6,6]):
        w,arm = key.split("/")
        branch = parent["branches"][w]
        require(branch["status"]=="hypothesis_gap" and not branch["remaining"],"blocked parent")
        source = branch["records"][:-1] if arm=="minus" else branch["records"]
        rows = [dict(methods=r["methods"],answer=r["answer"]) for r in source]
        require(len(rows)==n and set(parent["symbols"])==set("BTD") and
                all(set(x["methods"])<=set(parent["symbols"]) for x in rows),"wrong projection")
        jobs[key] = dict(symbols=parent["symbols"],records=rows,old_rules=parent["old_rules"])
    return jobs


def ticket(i,key,data):
    require(1<=i<=4 and key==ORDER[i-1],"budget or order")
    return dict(index=i,key=key,sha256=sha256(wire.packet(build(**data))).hexdigest())


def plan():
    cfg = setup()
    parent = restore_parent(cfg)
    jobs = tasks(parent)
    slots = [ticket(i,k,v) for i,(k,v) in enumerate(jobs.items(),1)]
    return dict(cfg=cfg,parent=parent,jobs=jobs,slots=slots)


def reproduce(t,record,plan_data,mode):
    key = t["key"]
    job = plan_data["jobs"][key]
    event = record["response"]
    require(t==ticket(t["index"],key,job) and record["files"]==sorted(FILES) and
            record["prompt"]==build(**job) and event["request_sha256"]==t["sha256"],"request mismatch")
    if mode=="live" and not event.get("error"):
        require(event["model"]==wire.MODEL and event["http"]==200,"wrong model")
    return collect(event,key,plan_data["parent"]["branches"][key.split("/")[0]]["head"],
                   job["symbols"],digest(record))


def verify_generation(folder):
    sealed = read(folder/"generation.json")
    files = sealed["files"]
    for k,h in files.items():
        require(checksum(folder/k)==h,"changed "+k)
    fixed = read(folder/"plan.json")
    require(plan()==fixed,"protocol drift")
    batches = read(folder/"proposals.json")
    for t in fixed["slots"]:
        i,k = t["index"],t["key"]
        if f"response-{i}.json" not in files:
            require(batches[k]["state"]=="generation_error" and sealed["stop"],"missing response")
            continue
        require(read(folder/f"attempt-{i}.json")==t,"reservation changed")
        value = reproduce(t,read(folder/f"response-{i}.json"),fixed,sealed["mode"])
        require(value==batches[k],"proposal changed")
    return fixed,batches


def generate(mode):
    require(mode in ("live","mock"),"mode")
    folder = BASE/(mode+"01")
    require(folder.resolve()==folder and not folder.exists(),"one run only")
    fixed = plan()
    if mode=="live":
        require(verify_generation(BASE/"mock01")[0]==fixed and
                not list(BASE.glob("live*/attempt-*.json")),"missing mock or budget spent")
    folder.mkdir(parents=True,exist_ok=False)
    start = perf_counter()
    cfg = fixed["cfg"]
    seal = save(folder/"plan.json",fixed)
    count,stop,batches = 0,None,{}
    if mode=="live":
        check = isolated("models",{},cfg)
        save(folder/"models.json",check)
        if not check["confirmed"]:
            stop = "model_unverified"
    for t in fixed["slots"]:
        i,key = t["index"],t["key"]
        data = fixed["jobs"][key]
        parent = fixed["parent"]["branches"][key.split("/")[0]]["head"]
        if not stop:
            require(setup()==cfg and checksum(folder/"plan.json")==seal and
                    ticket(i,key,tasks(fixed["parent"])[key])==t and count==i-1,"plan mismatch")
            job = dict(data=data,sha256=t["sha256"])
            if mode=="mock":
                job["fixture"] = dict(proposals=[dict(rule="mock",when=["size","le",5],falsifier="mock")])
            save(folder/f"attempt-{i}.json",t)
            count += 1
            try:
                record = isolated("generate" if mode=="live" else "mock",job,cfg)
            except (ValueError,subprocess.SubprocessError,OSError) as exc:
                stop = type(exc).__name__
            else:
                save(folder/f"response-{i}.json",record)
                batches[key] = reproduce(t,record,fixed,mode)
                event = record["response"]
                print(i,key,batches[key]["state"],event.get("seconds"),flush=True)
                if event.get("error"):
                    stop = event["error"]
                continue
        batches[key] = collect(dict(error=stop),key,parent,data["symbols"],"unavailable")
    save(folder/"proposals.json",batches)
    files = {p.name:checksum(p) for p in folder.glob("*.json")}
    save(folder/"generation.json",dict(files=files,stop=stop,mode=mode,
         elapsed=round(perf_counter()-start,5),requests=count if mode=="live" else 0,
         model_checks=int(mode=="live")))


if __name__=="__main__":
    args = sys.argv[1:]
    if args==["--mock"]:
        generate("mock")
    elif args==["--live01"]:
        generate("live")
    elif args==["--verify-mock"]:
        verify_generation(BASE/"mock01")
        print("Verified four isolated mock sessions")
    else:
        raise SystemExit("explicit mode required")
