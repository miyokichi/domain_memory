"""Single-destination Phase 3F transport. No redirects, proxy, auth, retry or tools."""
from hashlib import sha256
import http.client
import json
from pathlib import Path
import sys
import time

HOST, PORT = "192.168.11.12", 8080
MODEL = "qwen3.8-flash-next"
OUT = Path(__file__).resolve().parent/"results/v03f/live01"


def packet(prompt):
    return json.dumps(dict(model=MODEL,temperature=0,stream=False,
                           messages=[dict(role="user",content=prompt)]),
                      ensure_ascii=False,allow_nan=False,separators=(",",":")).encode()


def exchange(event, payload=None):
    start = time.perf_counter()
    conn = http.client.HTTPConnection(HOST,PORT,timeout=15 if payload is None else 300)
    try:
        if payload is None:
            conn.request("GET","/v1/models")
        else:
            event["request_sha256"] = sha256(payload).hexdigest()
            conn.request("POST","/v1/chat/completions",payload,{"Content-Type":"application/json"})
        response = conn.getresponse()
        event["http"] = response.status
        if response.status!=200:
            raise ValueError("unexpected HTTP status")
        raw = response.read(2_000_001)
        if len(raw)>2_000_000:
            raise ValueError("response too large")
        event["response_sha256"] = sha256(raw).hexdigest()
        return json.loads(raw)
    finally:
        event["seconds"] = round(time.perf_counter()-start,5)
        conn.close()


def check():
    if OUT.resolve()!=OUT:
        raise ValueError("unexpected experiment path")
    OUT.mkdir(exist_ok=False)
    event = dict(host=HOST,port=PORT,model=MODEL,confirmed=False,
                 transport=sha256(Path(__file__).read_bytes()).hexdigest())
    try:
        data = exchange(event)["data"]
        event["confirmed"] = any(m.get("id")==MODEL for m in data)
    except Exception as exc:
        event["failure"] = type(exc).__name__
        event["errno"] = getattr(exc,"errno",None)
    with (OUT/"models.json").open("x",encoding="utf8") as f:
        json.dump(event,f,indent=2)
    print(event)
    if not event["confirmed"]:
        raise SystemExit(1)


def infer(prompt):
    event = {}
    try:
        result = exchange(event,packet(prompt))
        if result.get("model")!=MODEL:
            event["error"] = "model mismatch"
            return event
        choice, = result["choices"]
        message = choice["message"]
        if message.get("tool_calls") or message.get("function_call"):
            event["error"] = "unexpected tool request"
            return event
        usage = result.get("usage") or {}
        event.update(model=MODEL,id=result.get("id"),finish=choice.get("finish_reason"),
                     body=message.get("content"),tokens={k:usage.get(k) for k in
                     ("prompt_tokens","completion_tokens","total_tokens")})
    except Exception as exc:
        event.update(error=type(exc).__name__,errno=getattr(exc,"errno",None))
    return event


if __name__=="__main__":
    if sys.argv[1:]!=["--models"]:
        raise SystemExit("only --models is available")
    check()
