"""Single authorized LAN destination. No environment-based client or URL handling."""
from pathlib import Path
import http.client
import json
import sys
import time
from hashlib import sha256

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT)]
MODEL = "qwen3.8-flash-next"


def save(name, obj):
    with (HERE / name).open("x", encoding="utf8", newline="\n") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False, sort_keys=True, allow_nan=False)
        f.write("\n")


def checksum(path):
    return sha256(path.read_bytes()).hexdigest()


def ask(messages, events, **options):
    payload = dict(model=MODEL, temperature=0, stream=False, messages=messages, **options)
    raw = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode()
    event = dict(request_sha256=sha256(raw).hexdigest())
    events.append(event)
    start = time.perf_counter()
    conn = http.client.HTTPConnection("192.168.11.12", 8080, timeout=120)
    try:
        conn.request("POST", "/v1/chat/completions", raw, {"Content-Type": "application/json"})
        reply = conn.getresponse()
        event["http"] = reply.status
        if reply.status != 200:
            raise RuntimeError(f"HTTP {reply.status}")
        result = json.loads(reply.read(2_000_000))
        event["served_model"] = result.get("model")
        if result.get("model") != MODEL:
            raise RuntimeError("model mismatch")
        choice = result["choices"][0]
        event["finish"] = choice.get("finish_reason")
        message = choice["message"]
        return {k: message[k] for k in ("content", "tool_calls") if k in message}
    except Exception as exc:
        event["error"] = type(exc).__name__
        raise
    finally:
        event["seconds"] = round(time.perf_counter()-start, 4)
        conn.close()


def check():
    log = dict(model=MODEL, temperature=0, synthetic_only=True, events=[], generation=False,
               forced_tool_roundtrip=False)
    try:
        answer = ask([dict(role="user", content="READY とだけ答えてください。")], log["events"])
        log["reply"] = answer.get("content")
        log["generation"] = bool((log["reply"] or "").strip())
        log["exact"] = (log["reply"] or "").strip() == "READY"
        tools = [dict(type="function", function=dict(name="read_note", description="合成の検査用メモを取得する",
                 parameters=dict(type="object", properties={"id":dict(type="string")},
                                 required=["id"], additionalProperties=False)))]
        user = dict(role="user", content="read_noteを1回だけ呼び出し、ID demo の値を取得してください。その後に取得した文字列だけを答えてください。")
        a = ask([user], log["events"], tools=tools)
        log["tool_request"] = a
        calls = a.get("tool_calls") or []
        if len(calls) != 1:
            return
        c = calls[0]
        if not c.get("id") or c["function"]["name"] != "read_note" or json.loads(c["function"]["arguments"]) != {"id":"demo"}:
            return
        reply = dict(role="tool", tool_call_id=c["id"], content="DM-6821")
        b = ask([user, dict(role="assistant", content="", tool_calls=calls), reply], log["events"], tools=tools)
        log["returned"] = b.get("content")
        log["forced_tool_roundtrip"] = (b.get("content") or "").strip() == "DM-6821" and not b.get("tool_calls")
    finally:
        save("e1.json", log)
        print(log["generation"], log.get("exact"), log["forced_tool_roundtrip"], log["events"])


if __name__ == "__main__":
    check()
