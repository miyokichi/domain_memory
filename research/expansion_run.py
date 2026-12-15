"""3F.3 sealed experiment controller. Live requests require the explicit one-shot CLI."""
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

from discovery_trial import decode, encode, require
from expansion import (admit, branch, digest, fact, matrix, proposals, qualify, review_event)
from expansion_worker import BASE, TRANSPORT, prompt as build_prompt
import live3f_wire as wire

KIT = ROOT/"v03f3_start"
DEST = ROOT/"results/v03f3"
LIVE = DEST/"live01"
HISTORY = ROOT/"results/v03f2/run01/histories.json"
PINS = ROOT/"expansion_inputs.json"


def checksum(path):
    return sha256(path.read_bytes()).hexdigest()


def locked(path, expected):
    raw = path.read_bytes()
    require(sha256(raw).hexdigest()==expected,"changed "+path.name)
    return json.loads(raw)


def save(path, obj):
    raw = encode(obj)+b"\n"
    with path.open("xb") as f:
        f.write(raw)
    return sha256(raw).hexdigest()


PINS_SHA = "e27707c52d2eb46347fb3e83417ed76ff734750526706e4f701add1e6d911623"
HASHES = locked(PINS,PINS_SHA)
require(checksum(KIT/"prompts.py")==HASHES["prompts.py"],"prompt change")
from v03f3_start import prompts


def config():
    check = locked(wire.OUT/"models.json","032393208f490f35d4b32d7db223d4b17f3a54831d0d32e27b5611a8d1d1ee4f")
    require(check["confirmed"] and check["http"]==200 and
            (check["host"],check["port"],check["model"],check["transport"])==
            (wire.HOST,wire.PORT,wire.MODEL,checksum(ROOT/"live3f_wire.py")),"transport change")
    histories = locked(HISTORY,"da62d02622c00047a32af553d8572aee0704678cc889184df52f6b7753941631")
    gates = {}
    for name in ("S13","S14"):
        state = histories[name]["history"][-1]
        gates[name] = dict(status=state["status"],head=state["snapshot_id"],
                           generate=admit(state),conflicts=state["conflicts"])
    require(gates["S13"]["generate"] and not gates["S14"]["generate"],"wrong gate")
    files = {k:checksum(ROOT/k) for k in sorted(BASE|{"live3f_wire.py","expansion_run.py"})}
    require(all(checksum(KIT/k)==v for k,v in HASHES.items()),"kit changed")
    return dict(gates=gates,code=files,kit=HASHES,limit=21,model=wire.MODEL,
                temperature=0,retries=0,order=["generate","old","new","extract x18"])


def invoke(op, data, source=None, cfg=None):
    with TemporaryDirectory(dir=ROOT) as tmp:
        work = Path(tmp)
        for k in TRANSPORT if op in ("live","mock","models") else BASE:
            p = KIT/k if k=="prompts.py" else ROOT/k
            raw = p.read_bytes()
            if cfg:
                h = cfg["kit"][k] if k=="prompts.py" else cfg["code"][k]
                require(sha256(raw).hexdigest()==h,"module change")
            (work/k).write_bytes(raw)
        if source is not None:
            (work/"data.json").write_bytes(source)
        env = {k:v for k,v in os.environ.items() if k.upper() in ("SYSTEMROOT","WINDIR")}
        env.update(HOME=tmp,USERPROFILE=tmp,TMP=tmp,TEMP=tmp,TMPDIR=tmp)
        proc = subprocess.run([sys.executable,"-I","-S","-B","-X","utf8","expansion_worker.py",op],
                              input=encode(data),cwd=work,env=env,capture_output=True,timeout=330)
        require(proc.returncode==0,proc.stderr.decode())
        return json.loads(proc.stdout)


def prompt(task):
    return build_prompt(task,prompts)


def projected(task,symbols,rules,cards):
    return dict(kind="predict",task=task,symbols=symbols,cards=cards,
                rules=[dict(id=r["id"],rule=r["rule"]) for r in rules])


def reserve(index,stage,body):
    require(1<=index<=21,"inference limit")
    return dict(index=index,stage=stage,sha256=sha256(wire.packet(body)).hexdigest())


def mock_data():
    return {
        "inputs/seed.json":dict(task="inventory",symbols={"R":"red"},
                               records=[dict(id="r",methods=["R"],answer="include")]),
        "inputs/probes.json":dict(symbols={"B":"blue"},cards={"b":["B"]}),
        "inputs/new_cards.json":dict(symbols={"Y":"yellow"},cards={"y":["Y"]}),
        "inputs/notes.json":[dict(id="paper",text="yellow")],
        "review/answers.json":{"paint":{"b":"include"}}
    }


class Trial:
    def __init__(self, folder, mode, replay=None):
        self.folder,self.mode,self.replay = folder,mode,replay
        self.hashes = {}
        self.count = 0
        self.cfg = None if mode=="mock" else config()
        self.fixture = [
            dict(hypotheses=[dict(id=h,rule="colors "+h,falsifier="counter "+h) for h in "AB"]),
            dict(predictions={"A":dict(r="include",b="include"),"B":dict(r="include",b="exclude")}),
            dict(predictions={"A":dict(y="include"),"B":dict(y="exclude")}),
            dict(id="paper",status="complete",quotes=["yellow"],reason=None)
        ]

    def put(self,k,data):
        self.hashes[k] = save(self.folder/(k+".json"),data)

    def get(self,k):
        return locked(self.folder/(k+".json"),self.hashes[k])

    def load(self,k,data=None):
        if self.mode=="mock":
            raw = encode(mock_data()[k])
        else:
            raw = (KIT/k).read_bytes()
            require(sha256(raw).hexdigest()==HASHES[k],"input change")
        return invoke("review" if data is not None else "load",data or {},raw,self.cfg)

    def request(self,stage,task):
        body = prompt(task)
        self.count += 1
        reservation = reserve(self.count,stage,body)
        name = f"response-{self.count:02}"
        self.put(f"attempt-{self.count:02}",reservation)
        data = dict(task=task,sha256=reservation["sha256"])
        if self.replay:
            record = self.replay.get(name)
        else:
            if self.mode=="mock":
                data["fixture"] = self.fixture[{"generate":0,"old":1,"new":2,"extract":3}[stage]]
            else:
                require(self.mode=="live" and self.folder==LIVE and self.cfg==self.get("config")
                        and self.get("models")["confirmed"] and config()==self.cfg,"live gate")
            record = invoke(self.mode,data,cfg=self.cfg)
        self.put(name,record)
        event = record["response"]
        require(record["files"]==sorted(TRANSPORT) and record["prompt"]==body and
                event["request_sha256"]==data["sha256"],"request audit failed")
        if self.mode!="mock":
            require(not event.get("error") and event["model"]==wire.MODEL and event["http"]==200,
                    "transport or model error")
            if not self.replay:
                print(self.count,stage,event["finish"],event["seconds"],flush=True)
        return event


def unpack(event):
    require(event["finish"]=="stop","unfinished response")
    return decode(event["body"])


def parse_fact(event,note):
    try:
        return fact(unpack(event),note)
    except (KeyError,ValueError,TypeError,RecursionError) as exc:
        return dict(id=note["id"],status="error",quotes=[],reason=str(exc) or "invalid response"),[]


def predict(t,stage,task,symbols,rules,cards):
    if not rules:
        return {}
    event = t.request(stage,projected(task,symbols,rules,cards))
    try:
        return matrix(unpack(event),rules,cards)
    except (ValueError,TypeError,RecursionError) as exc:
        t.put(stage+"-error",dict(error=str(exc)))
        return None


def review(t,frozen,fit):
    old,probes,start = frozen["old"],frozen["probes"],fit["start"]
    version = digest(frozen)
    answers = "review/answers.json"
    branches,plan = {},dict(start=start,branches={})
    for w in t.load(answers,{}):
        log, events = [], []
        s = branch(old,probes,start,w,version,events)
        while s["next"]:
            q = s["next"]
            a = t.load(answers,dict(world=w,q=q))
            events.append(review_event(s,q,a,f"{answers}#/{w}/{q}@"+digest([w,q,a])))
            s = branch(old,probes,start,w,version,events)
            log.append(dict(q=q,answer=a,remaining=s["remaining"]))
        branches[w] = dict(events=events,snapshot=s)
        plan["branches"][w] = dict(log=log,remaining=s["remaining"])
    memory = dict(version=version,frozen=frozen,old=old,probes=probes,
                  targets=frozen["targets"],branches=branches)
    t.put("memory",memory)
    restored = invoke("restore",t.get("memory"),cfg=t.cfg)
    require(restored["memory_sha256"]==digest(memory) and restored["start"]==start,"restart failed")
    t.put("restored",restored)
    return plan,[r for r in restored["rules"] if r["id"] in restored["start"]]


def run_trial(t):
    seed = t.load("inputs/seed.json")
    event = t.request("generate",dict(kind="generate",seed=seed))
    try:
        proposed = proposals(unpack(event))
    except (ValueError,TypeError,RecursionError) as exc:
        proposed = dict(raw=None,rules=[],invalid=[],error=str(exc))
    proposed["persistent"] = {r["id"]:digest([seed["task"],r["rule"],r["falsifier"]])
                              for r in proposed["rules"]}
    t.put("proposals",proposed)
    rules = t.get("proposals")["rules"]
    probes = t.load("inputs/probes.json")
    symbols = {**seed["symbols"],**probes["symbols"]}
    targets = {r["id"]:r["answer"] for r in seed["records"]}
    cards = {r["id"]:r["methods"] for r in seed["records"]}
    cards.update(probes["cards"])
    old = None if "error" in proposed else predict(t,"old",seed["task"],symbols,rules,cards)
    frozen = dict(rules=rules,old=old,targets=targets,probes=probes["cards"],seed=seed,
                  symbols=symbols,proposal_sha256=t.hashes["proposals"],
                  parent=t.cfg["gates"]["S13"]["head"] if t.cfg else "mock")
    t.put("frozen",frozen)
    plan = new = None
    if old is not None:
        fit = qualify(old,targets,probes["cards"])
        t.put("qualification",fit)
        plan,initial = review(t,t.get("frozen"),fit)
        extra = t.load("inputs/new_cards.json")
        symbols.update(extra["symbols"])
        cards.update(extra["cards"])
        new = predict(t,"new",seed["task"],symbols,initial,extra["cards"])
    t.put("transfer",dict(new=new,plan=plan))
    notes = t.load("inputs/notes.json")
    require(t.mode=="mock" or len(notes)==18,"observation count")
    facts,audit = {},{}
    for note in notes:
        key = note["id"]
        event = t.request("extract",dict(kind="extract",note=note))
        facts[key],spans = parse_fact(event,note)
        audit[key] = dict(note=note,spans=spans,session=t.count)
    t.put("citations",audit)
    bundle = dict(old=old,new=new,plan=plan,facts=facts)
    t.put("bundle",bundle)
    outputs = None if new is None else invoke("compare",dict(bundle=bundle,symbols=symbols,cards=cards),cfg=t.cfg)
    t.put("outputs",outputs)


def verify_outputs(outputs,result):
    for w,r in result["results"].items():
        require(outputs["before"]==r["before"]["outputs"] and
                outputs["after"][w]==r["after"]["outputs"],"independent output mismatch")


def replay(t):
    with TemporaryDirectory(dir=ROOT) as tmp:
        fresh = Trial(Path(tmp),t.mode,replay=t)
        run_trial(fresh)
        sealed = {k:v for k,v in t.hashes.items() if k not in ("config","models")}
        require(fresh.hashes==sealed and fresh.count==t.count,"saved response replay mismatch")
        return dict(matches=True,requests_audited=t.count,inferences=0)


def grade(t):
    require(t.cfg==config(),"protocol changed")
    outputs = t.get("outputs")
    if outputs is None:
        return None
    t.get("bundle")
    # The distributed scorer imports its own sibling lab.engine. Run only after sealing.
    proc = subprocess.run([sys.executable,"-E","-s","-S","-B","-X","utf8","score.py",
                           str(t.folder/"bundle.json")],cwd=KIT,capture_output=True,timeout=30)
    require(proc.returncode==0,proc.stderr.decode())
    result = decode(proc.stdout.decode())
    verify_outputs(outputs,result)
    return result


def manifest(t,start,status):
    for k in t.hashes:
        t.get(k)
    count = sum(k.startswith("attempt-") for k in t.hashes)
    return dict(mode=t.mode,files=dict(t.hashes),status=status,
                inference_count=count if t.mode=="live" else 0,requests=count,
                model_checks=int("models" in t.hashes),elapsed=round(perf_counter()-start,4))


def verify(folder):
    seal = json.loads((folder/"checksums.json").read_bytes())
    for name,h in seal.items():
        require(checksum(folder/name)==h,"artifact changed")
    meta = locked(folder/"manifest.json",seal["manifest.json"])
    t = Trial(folder,meta["mode"])
    t.hashes,t.count = meta["files"],meta["requests"]
    for k in t.hashes:
        t.get(k)
    require(t.get("config")==t.cfg and meta["status"]=="finished","invalid run")
    require(replay(t)==locked(folder/"replay.json",seal["replay.json"]),"audit mismatch")
    if t.mode=="live":
        require(grade(t)==locked(folder/"scores.json",seal["scores.json"]),"changed grading")
    print("Verified sealed artifacts and response replay offline:", t.count)


def execute(mode):
    folder = LIVE if mode=="live" else DEST/"mock01"
    require(folder.resolve()==folder,"unexpected output path")
    t = Trial(folder,mode)
    folder.mkdir(parents=True,exist_ok=False)
    start = perf_counter()
    t.put("config",t.cfg)
    try:
        if mode=="live":
            t.put("models",invoke("models",{},cfg=t.cfg))
            require(t.get("models")["confirmed"],"LAN model not verified")
        run_trial(t)
    except Exception as exc:
        save(folder/"manifest.json",dict(manifest(t,start,"stopped"),error=str(exc),score=None))
        raise
    save(folder/"manifest.json",manifest(t,start,"finished"))
    save(folder/"replay.json",replay(t))
    if mode=="live":
        save(folder/"scores.json",grade(t))
    save(folder/"checksums.json",{p.name:checksum(p) for p in sorted(folder.glob("*.json"))})
    print("Sealed", mode, t.count, "sessions")


if __name__=="__main__":
    options = sys.argv[1:]
    if options==["--verify"]:
        verify(LIVE)
    elif options==["--mock"]:
        execute("mock")
    elif options==["--live01"]:
        execute("live")
    else:
        raise SystemExit("select --mock, --verify or --live01")

