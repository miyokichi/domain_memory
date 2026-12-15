"""3H isolated single-purpose process. No project paths or inherited profile."""
from hashlib import sha256
import json
from pathlib import Path
import sys

def respond(action,job):
    here = Path.cwd()
    files = sorted(p.name for p in here.iterdir())
    if action=="history":
        if files!=["history.json","reform_session.py"]:
            raise ValueError("unexpected answer sources")
        raw = Path("history.json").read_bytes()
        table = json.loads(raw)
        return dict(answer=table[job["world"]][job["q"]],source=sha256(raw).hexdigest())
    if files!=["live3f_wire.py","prompt.py","reform_session.py"]:
        raise ValueError("unexpected generation files")
    sys.path.insert(0,str(here))
    import live3f_wire as wire
    import prompt
    if action=="models":
        result = dict(confirmed=False,model=wire.MODEL)
        try:
            result["confirmed"] = any(r["id"]==wire.MODEL for r in wire.exchange(result)["data"])
        except Exception as exc:
            result.update(error=type(exc).__name__,errno=getattr(exc,"errno",None))
        return result
    body = prompt.build(**job["data"])
    h = sha256(wire.packet(body)).hexdigest()
    if h!=job["sha256"]:
        raise ValueError("payload changed")
    if action=="mock":
        response = dict(request_sha256=h,body=json.dumps(job["fixture"]),finish="stop")
    elif action=="generate":
        response = wire.infer(body)
    else:
        raise ValueError("invalid action")
    return dict(prompt=body,files=files,response=response)


if __name__=="__main__":
    data = respond(sys.argv[1],json.loads(sys.stdin.buffer.read()))
    sys.stdout.buffer.write(json.dumps(data,allow_nan=False).encode())
