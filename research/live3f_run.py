"""One exclusive Phase 3F live run. No access to test labels or past conversations."""
from hashlib import sha256
import os
from pathlib import Path
from shutil import copyfile
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

ROOT = Path(__file__).resolve().parent
if __name__=="__main__":
    sys.path.insert(0,str(ROOT))

from demo_discovery import (ARMS, PROMPT, WORKER, arm_file, checksum, frozen_pack,
                            locked, read, records, save, settings, tasks)
from discovery_trial import decode, encode, evaluate, prompt_for, require
from live3f_wire import HOST, PORT, MODEL, OUT, packet
from v03f_start import prompts

SESSION = ROOT/"live3f_session.py"
WIRE = ROOT/"live3f_wire.py"
SOURCES = (PROMPT, WORKER, SESSION, WIRE)


def plan():
    check = read(OUT/"models.json")
    require(OUT.resolve()==OUT and check["confirmed"] and check["http"]==200
            and (check["host"],check["port"],check["model"])==(HOST,PORT,MODEL)
            and check["transport"]==checksum(WIRE),"unverified server or client")
    cfg = settings("3F-live01")
    require(cfg["controller"]=="92b172ba6f95add638c250509ddf85aa8e0f57f45afb68a45844e7fd71676780"
            and cfg["worker"]=="6f61945b79a99a009f99b20ff4a5b9683d523d6ee5329f099a6b21b81b16a1b8",
            "changed offline protocol")
    cfg.update(mode="live",model=MODEL,server=[HOST,PORT],models_sha256=checksum(OUT/"models.json"),
               runner=checksum(Path(__file__)),staged={p.name:checksum(p) for p in SOURCES})
    return cfg


def reservation(task,index):
    require(1<=index<=33,"request limit")
    prompt = prompt_for(prompts,task)
    return dict(session=index,arm=task["stage"],obs=task.get("record",{}).get("obs"),
                sha256=sha256(packet(prompt)).hexdigest())


def audit(task,record,expected):
    require(record["attempt"]==expected and record["prompt"]==prompt_for(prompts,task)
            and record["files"]==sorted(p.name for p in SOURCES),"request scope")
    response = record["response"]
    require(response["request_sha256"]==expected["sha256"],"request hash mismatch")
    require(response.get("error") or (response["http"]==200 and response["model"]==MODEL),"wrong model")
    require(evaluate(task,response)==record["result"],"response replay mismatch")


def execute(task,index,cfg):
    expected = reservation(task,index)
    require(plan()==cfg,"configuration changed")
    with TemporaryDirectory(dir=ROOT) as tmp:
        for p in SOURCES:
            target = Path(tmp)/p.name
            copyfile(p,target)
            require(checksum(target)==cfg["staged"][p.name],"staging mismatch")
        env = {k:v for k,v in os.environ.items() if k.upper() in ("SYSTEMROOT","WINDIR")}
        env.update(HOME=tmp,USERPROFILE=tmp,TMP=tmp,TEMP=tmp,TMPDIR=tmp)
        # Exclusive pre-send journal. No path for retry or resume after a failure.
        save(OUT/f"attempt-{index:02}.json",expected)
        proc = subprocess.run([sys.executable,"-I","-B","-S","-X","utf8",SESSION.name],
                              input=encode(dict(task=task,sha256=expected["sha256"])),
                              cwd=tmp,env=env,capture_output=True,timeout=330)
        require(proc.returncode==0,"isolated worker failed")
        result = dict(decode(proc.stdout.decode()),attempt=expected)
    save(OUT/f"response-{index:02}.json",result)
    audit(task,result,expected)
    event = result["response"]
    print(index,task["stage"],result["result"]["state"],event["seconds"],flush=True)
    require(not event.get("error"),"connection or model verification failure")
    return result


def run():
    start = perf_counter()
    cfg = plan()
    require(set(p.name for p in OUT.iterdir())=={"models.json"},"one run only")
    plan_hash = save(OUT/"plan.json",cfg)
    first = execute(dict(stage="discovery",records=records("discovery")),1,cfg)
    frozen_hash = save(OUT/"frozen.json",frozen_pack(cfg["version"],first))
    save(OUT/"freeze.json",dict(frozen_sha256=frozen_hash,discovery_sha256=checksum(OUT/"response-01.json")))
    # Only now read the transfer set. No target or discovery examples are passed along.
    frozen = locked(OUT/"frozen.json",frozen_hash)
    events = []
    for index,task in enumerate(tasks(frozen["definitions"],records("transfer")),2):
        locked(OUT/"frozen.json",frozen_hash)
        event = execute(task,index,cfg)
        events.append(dict(event,arm=task["stage"]))
    locked(OUT/"frozen.json",frozen_hash)
    require(checksum(OUT/"plan.json")==plan_hash and plan()==cfg,"runner changed")
    for arm in ARMS:
        save(OUT/(arm+".json"),arm_file(arm,frozen_hash,events))
    files = {p.name:checksum(p) for p in sorted(OUT.glob("*.json"))}
    save(OUT/"manifest.json",dict(mode="live",files=files,inferences=len(events)+1,model_checks=1,
                                 state=first["result"]["state"],elapsed=perf_counter()-start))


if __name__=="__main__":
    require(sys.argv[1:]==["--live01"],"explicit single-run option required")
    run()
