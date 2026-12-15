"""Restricted subprocess entry points for 3F.3. One task, then exit."""
from hashlib import sha256
import json
from pathlib import Path
import sys

BASE = {"expansion_worker.py","discovery_trial.py","expansion.py"}
TRANSPORT = BASE | {"live3f_wire.py","prompts.py"}


def prompt(data, prompts=None):
    if prompts is None:
        import prompts
    kind = data["kind"]
    if kind=="generate":
        return prompts.generate(data["seed"])
    if kind=="extract":
        return prompts.extract(data["note"])
    if kind=="predict":
        return prompts.predict(data["task"],data["symbols"],data["rules"],data["cards"])
    raise ValueError("unknown request")


def restore_memory(memory):
    from expansion import restore, qualify, require, digest
    old, probes = memory["old"],memory["probes"]
    version = digest(memory["frozen"])
    require(version==memory["version"],"changed version")
    start = qualify(old,memory["targets"],probes)["start"]
    require(old==memory["frozen"]["old"] and probes==memory["frozen"]["probes"]
            and memory["targets"]==memory["frozen"]["targets"],"changed context")
    for w,record in memory["branches"].items():
        saved = record["snapshot"]
        restore(saved,old,probes,start,w,version,record["events"])
        require(saved["stop"],"unfinished review")
    return dict(ok=True, rules=memory["frozen"]["rules"],start=start,
                memory_sha256=digest(memory))


def action(op,data):
    from discovery_trial import require
    files = sorted(p.name for p in Path.cwd().iterdir())
    expected = BASE
    if op in ("live","mock","models"):
        expected = TRANSPORT
    elif op in ("review","load"):
        expected = BASE | {"data.json"}
    require(set(files)==expected,"unexpected staged files")
    if op in ("review","load"):
        payload = json.loads(Path("data.json").read_bytes())
        if op=="load":
            return payload
        if not data:
            return sorted(payload)
        return payload[data["world"]][data["q"]]
    if op=="restore":
        return restore_memory(data)
    if op=="compare":
        from expansion import compare
        return compare(**data)
    from live3f_wire import MODEL, exchange, packet, infer
    if op=="models":
        event = dict(confirmed=False,model=MODEL)
        try:
            info = exchange(event)
            event["confirmed"] = any(m["id"]==MODEL for m in info["data"])
        except Exception as exc:
            event.update(error=type(exc).__name__,errno=getattr(exc,"errno",None))
        return event
    require(op in ("live","mock"),"bad mode")
    body = prompt(data["task"])
    h = sha256(packet(body)).hexdigest()
    require(h==data["sha256"],"unexpected message")
    if op=="mock":
        response = dict(request_sha256=h,finish="stop",body=json.dumps(data["fixture"]))
    else:
        response = infer(body)
    return dict(files=files,prompt=body,response=response)


if __name__=="__main__":
    sys.path.insert(0,str(Path.cwd()))
    from discovery_trial import encode,decode
    sys.stdout.buffer.write(encode(action(sys.argv[1],decode(sys.stdin.buffer.read().decode()))))
