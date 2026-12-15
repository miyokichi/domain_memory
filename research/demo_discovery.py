"""Phase 3F offline controller. No model client, tool registration, or scoring."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
from shutil import copyfile
import subprocess
import sys
from tempfile import TemporaryDirectory

from discovery_trial import decode, encode, evaluate, project, prompt_for, require
from v03f_start import prompts

ROOT = Path(__file__).resolve().parent
KIT = ROOT/"v03f_start"
BASE = ROOT/"results/v03f"
WORKER = ROOT/"discovery_trial.py"
PROMPT = KIT/"prompts.py"
ARMS = ("brief","full")
DISCOVERY = "190e04df236aec9cb8d9cdac36b23b3ccd57b29650a3c9ebdf232e6681e63426"
TRANSFER = "c0b31f314be51e4e7379a3b929e11339eb79b60434202036e9191988808b3598"
PROMPT_HASH = "a087970353edafde049d03457c0f77f4471f152995724dddc309606bd0af2306"


def checksum(path):
    return sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def locked(path, expected):
    raw = path.read_bytes()
    require(sha256(raw).hexdigest()==expected,"changed artifact: "+path.name)
    return json.loads(raw)


def save(path,data):
    raw = encode(data)+b"\n"
    with path.open("xb") as stream:
        stream.write(raw)
    return sha256(raw).hexdigest()


def settings(version):
    require(checksum(PROMPT)==PROMPT_HASH,"prompt change")
    return dict(version=version,mode="offline_mock",temperature=0,retries=0,limit=33,
                controller=checksum(Path(__file__)),worker=checksum(WORKER),prompt=PROMPT_HASH,
                discovery=DISCOVERY,transfer=TRANSFER)


def records(stage):
    data = locked(KIT/stage/"records.json",DISCOVERY if stage=="discovery" else TRANSFER)
    require(len(data)==len({r["obs"] for r in data})==(6 if stage=="discovery" else 16),"coverage")
    return data


def invoke(task,plan):
    # No repository import path, environment history, responses from other tasks,
    # discovery files or scorer in the child. One isolated interpreter per event.
    with TemporaryDirectory(dir=ROOT) as tmp:
        work = Path(tmp)
        for source,key in ((WORKER,"worker"),(PROMPT,"prompt")):
            target = work/source.name
            copyfile(source,target)
            require(checksum(target)==plan[key],"changed worker dependency")
        env = {k:v for k,v in os.environ.items() if k.upper() in ("WINDIR","SYSTEMROOT")}
        env.update(HOME=tmp,USERPROFILE=tmp,TMP=tmp,TEMP=tmp,TMPDIR=tmp)
        proc = subprocess.run([sys.executable,"-I","-B","-S","-X","utf8",WORKER.name],
                              cwd=work,env=env,input=encode(task),capture_output=True,timeout=20)
        require(proc.returncode==0,proc.stderr.decode(errors="replace"))
        inventory = sorted(p.name for p in work.iterdir())
        require(inventory==sorted([WORKER.name,PROMPT.name]),"unexpected worker files")
        return dict(decode(proc.stdout.decode()),files=inventory)


def audit(task,event):
    expected = prompt_for(prompts,task)
    raw = encode(dict(temperature=0,messages=[dict(role="user",content=expected)]))
    require(event["prompt"]==expected and event["request_sha256"]==sha256(raw).hexdigest(),
            "prompt or request mismatch")
    require(evaluate(task,event["response"])==event["result"],"response replay mismatch")
    require(event["files"]==[WORKER.name,PROMPT.name],"unexpected staged inputs")


def check_projection(batch):
    # Fail closed if the proposed prose itself embeds discovery material.
    # Never edit a frozen definition to make it pass this boundary.
    forbidden = {v for r in records("discovery") for v in r.values()}
    for definition in batch:
        for value in definition.values():
            for item in value if isinstance(value,list) else [value]:
                require(not any(s in item for s in forbidden),"discovery material in transfer projection")


def tasks(definitions, observations):
    if definitions:
        projections = {arm:project(definitions,arm) for arm in ARMS}
        check_projection(projections["full"])
        for i,record in enumerate(observations):
            for arm in (ARMS if i%2==0 else ARMS[::-1]):
                yield dict(stage=arm,record=record,definitions=projections[arm])


def arm_file(arm,h,events):
    return dict(arm=arm,frozen_sha256=h,transfer_sha256=TRANSFER,
                rows=[row for e in events if e["arm"]==arm for row in e["result"]["rows"]])


def frozen_pack(version, event):
    return dict(version=version,discovery_sha256=DISCOVERY,definitions=event["result"]["definitions"])


def run(folder):
    folder = folder.resolve()
    require(folder.is_relative_to(ROOT),"outside project")
    folder.mkdir(parents=True,exist_ok=False)
    plan = settings("3F-mock-"+folder.name)
    hashes = {}
    def store(name,obj):
        hashes[name] = save(folder/name,obj)

    store("plan.json",plan)
    task = dict(stage="discovery",records=records("discovery"))
    first = dict(invoke(task,plan),session=1)
    audit(task,first)
    store("discovery.json",first)
    store("frozen.json",frozen_pack(plan["version"],first))
    h = hashes["frozen.json"]
    definitions = locked(folder/"frozen.json",h)["definitions"]
    # The discovery child has exited. No transfer text was staged before this point.
    events = []
    for session,task in enumerate(tasks(definitions,records("transfer")),2):
        require(session<=plan["limit"],"request budget exceeded")
        locked(folder/"frozen.json",h)
        event = dict(invoke(task,plan),session=session,arm=task["stage"],obs=task["record"]["obs"])
        audit(task,event)
        events.append(event)
    store("transfer.json",events)
    locked(folder/"frozen.json",h)
    for arm in ARMS:
        store(arm+".json",arm_file(arm,h,events))
    require(plan==settings(plan["version"]),"runner changed")
    for name,expected in hashes.items():
        locked(folder/name,expected)
    save(folder/"manifest.json",dict(files=hashes,mock_requests=1+len(events),live=None,
                                     connections=0,inferences=0,stage=first["result"]["state"]))


def verify(folder):
    manifest = read(folder/"manifest.json")
    hashes = manifest["files"]
    require(set(hashes)=={"plan.json","discovery.json","frozen.json","transfer.json","brief.json","full.json"},
            "incomplete file list")
    data = {name:locked(folder/name,h) for name,h in hashes.items()}
    plan = data["plan.json"]
    require(plan==settings("3F-mock-"+folder.name),"settings mismatch")
    first = data["discovery.json"]
    audit(dict(stage="discovery",records=records("discovery")),first)
    require(first["session"]==1 and manifest["stage"]==first["result"]["state"],"invalid discovery")
    frozen = data["frozen.json"]
    require(frozen==frozen_pack(plan["version"],first),"rewritten definitions")
    events = data["transfer.json"]
    expected = list(tasks(frozen["definitions"],records("transfer")))
    require(len(events)==len(expected) and len(events)+1==manifest["mock_requests"]<=plan["limit"],
            "request coverage")
    for i,(task,event) in enumerate(zip(expected,events),2):
        require(event["session"]==i and event["arm"]==task["stage"]
                and event["obs"]==task["record"]["obs"],"session order")
        audit(task,event)
    for arm in ARMS:
        require(data[arm+".json"]==arm_file(arm,hashes["frozen.json"],events),"changed prediction")
    require(manifest["live"] is None and manifest["connections"]==manifest["inferences"]==0,"not offline")
    return manifest


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run",type=str)
    parser.add_argument("--verify",action="store_true")
    args = parser.parse_args()
    folder = (BASE/args.run).resolve()
    require(folder.parent==BASE and folder.name==args.run,"choose a single new run name")
    if not args.verify:
        run(folder)
    print(verify(folder))
