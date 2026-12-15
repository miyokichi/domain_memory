"""Offline reconstruction of request hashes from synthetic inputs, with no HTTP client calls."""
from hashlib import sha256
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from live import HERE, MODEL, save
from grade import read
from e2 import inputs, json_text, PROMPT
from source_agent import MeasurementTool
from semantic_transfer import canonical
from semantic_proposal import require


def verify(event, messages, **options):
    body = dict(model=MODEL,temperature=0,stream=False,messages=messages,**options)
    data = json.dumps(body,ensure_ascii=False,allow_nan=False).encode()
    require(sha256(data).hexdigest()==event["request_sha256"], "request reconstruction mismatch")
    require(event["http"]==200 and event["served_model"]==MODEL,"different server response")


def e1():
    data = read(HERE/"e1.json")
    events = data["events"]
    verify(events[0],[dict(role="user",content="READY とだけ答えてください。")])
    tool = dict(name="read_note",description="合成の検査用メモを取得する",
                parameters=dict(type="object",properties={"id":dict(type="string")},required=["id"],additionalProperties=False))
    tools = [dict(type="function",function=tool)]
    task = dict(role="user",content="read_noteを1回だけ呼び出し、ID demo の値を取得してください。その後に取得した文字列だけを答えてください。")
    verify(events[1],[task],tools=tools)
    call, = data["tool_request"]["tool_calls"]
    require(call["function"]["name"]=="read_note" and json.loads(call["function"]["arguments"])=={"id":"demo"},"E1 tool")
    # Server field order is not retained by sorted JSON. Only these three keys and two fields are permitted.
    from itertools import permutations
    require(set(call)=={"id","type","function"} and set(call["function"])=={"name","arguments"},"E1 schema")
    for keys in permutations(call):
        for fn in permutations(call["function"]):
            c = {k:call[k] for k in keys}
            c["function"] = {k:call["function"][k] for k in fn}
            msgs = [task,dict(role="assistant",content="",tool_calls=[c]),
                    dict(role="tool",tool_call_id=c["id"],content="DM-6821")]
            try:
                verify(events[2],msgs,tools=tools)
                return len(events)
            except ValueError:
                pass
    raise ValueError("E1 result mismatch")


def e2():
    frozen, rows = inputs()
    quotes = [r["quote"] for r in rows if r["status"]=="linked"]
    calls = 0
    for i in range(1,4):
        events = read(HERE/f"e2-{i}.log.json")["events"]
        require(len(events)==len(quotes),"quote count")
        for quote,event in zip(quotes,events):
            verify(event,[dict(role="system",content=PROMPT),
                          dict(role="user",content=json_text(dict(frozen.payload(),text=quote)))],
                   response_format={"type":"json_object"})
            calls += 1
    return calls


def e3(index):
    from source_reader import inspect_book
    frozen, rows = inputs()
    plan = read(HERE/"e3-plan.json")
    evidence = inspect_book()
    controls = [e for e in evidence if e["row"]["status"]=="linked"][:2]
    tool = MeasurementTool
    schema = [dict(type="function",function=dict(name=tool.name,description=tool.description,
                                                parameters=tool.parameters))]
    count = 0
    for i, f in enumerate(index):
        data = read(HERE/f)
        e = (evidence+controls)[i]
        context = e["initial"] if i<12 else dict(e["initial"],evidence=e["row"])
        require(data["initial"]==context and data["control"]==(i>=12),"unexpected initial context")
        msgs = [dict(role="system",content=plan["prompt"]+canonical(frozen.payload())),
                dict(role="user",content=plan["task"]+"\n"+canonical(context))]
        for j, event in enumerate(data["events"]):
            if j:
                c = data["attempts"][j-1]
                require(c["name"]==tool.name,"wrong tool")
                key = {k:e["initial"][k] for k in ("id","cell")}
                result = (canonical({k:e[k] for k in ("row","sha256","rule","next")})
                          if c["arguments"]==key else "対象を照合できません。")
                msgs.extend([dict(role="assistant",content="",tool_calls=[dict(id=c["id"],type="function",
                             function=dict(name=c["name"],arguments=canonical(c["arguments"])))]),
                             dict(role="tool",tool_call_id=c["id"],content=result)])
            verify(event,msgs,tools=schema,tool_choice="auto")
            count += 1
    return count


if __name__=="__main__":
    files = [n for n,h in read(HERE/"e3-index.json")]
    require(len(files)==14,"incomplete agent experiment")
    counts = dict(e1=e1(),e2=e2(),e3=e3(files))
    save("wire-check.json",dict(matched=counts,total=sum(counts.values()),model=MODEL,
         method="reconstruct JSON body SHA-256 from synthetic data and same-run tool calls",
         model_list=dict(status=200,ids=[MODEL]),new_inference_calls=0))
    print(counts)
