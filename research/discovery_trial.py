"""3F isolated single-request worker. Only standard library and the pinned prompts."""
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys

FENCE = re.compile(r"```(?:json)?[ \t]*\r?\n(.*?)\r?\n```",re.S)
BRIEF = ("temporary_id","proposed_name","vocabulary")
FULL = BRIEF + ("subject","definition","exclude","extract_when")


def require(valid, why):
    if not valid:
        raise ValueError(why)


def text(x):
    return isinstance(x,str) and bool(x.strip())


def encode(obj):
    return json.dumps(obj,ensure_ascii=False,allow_nan=False,separators=(",",":")).encode()


def decode(body):
    def unique(items):
        obj = dict(items)
        require(len(obj)==len(items),"duplicate JSON key")
        return obj
    require(text(body),"empty response")
    raw = body.strip(" \t\n\r")
    match = FENCE.fullmatch(raw)
    obj = json.loads(match[1] if match else raw,object_pairs_hook=unique)
    require(isinstance(obj,dict),"object required")
    encode(obj)  # Reject non-finite numbers including overflow.
    return obj


def span(source, row):
    value = row["value"]
    require(text(value),"empty value")
    if "quote_start" in row:
        start = row["quote_start"]
        require(type(start) is int and start>=0 and source.startswith(value,start),"incorrect offset")
    else:
        start = source.find(value)
        require(start>=0 and source.rfind(value)==start,"missing or ambiguous literal")
    return [start,start+len(value),value]


def response(event, field):
    require(event.get("finish")=="stop","unfinished response")
    obj = decode(event["body"])
    require(set(obj)=={field} and isinstance(obj[field],list),"wrong response schema")
    return obj[field]


def candidate(d, counts, index):
    fields = {"temporary_id","proposed_name","subject","definition","extract_when"}
    require(isinstance(d,dict) and set(d)==fields|{"exclude","values"},"definition fields")
    require(all(text(d[k]) for k in fields),"blank definition field")
    key = d["temporary_id"]
    require(re.fullmatch("[a-zA-Z0-9]+",key),"invalid ID")
    require(counts[key]==1,"duplicate ID")
    exclusions = d["exclude"]
    require(isinstance(exclusions,list) and exclusions and all(map(text,exclusions))
            and len(set(exclusions))==len(exclusions),"invalid exclusions")
    require(isinstance(d["values"],list),"values array required")
    anchors = {}
    for v in d["values"]:
        keys = {"obs","ref","value"}
        require(isinstance(v,dict) and set(v) in (keys,keys|{"quote_start"}),"value fields")
        obs = v["obs"]
        require(text(obs) and obs in index and obs not in anchors,"invalid observation")
        record = index[obs]
        require(v["ref"]==record["ref"],"wrong reference")
        anchors[obs] = dict(obs=obs,ref=v["ref"],value=v["value"],span=span(record["text"],v))
    vocab = sorted({v["value"] for v in anchors.values()})
    require(len(vocab)>=2,"insufficient distinct values")
    return dict(d,values=list(anchors.values()),vocabulary=vocab,missing_value_policy="unknown")


def discover(records, event):
    index = {r["obs"]:r for r in records}
    require(len(index)==len(records),"duplicate observations")
    if event.get("error"):
        return dict(state="transport_error",error=event["error"],definitions=[],rejected=[])
    try:
        batch = response(event,"definitions")
        require(len(batch)<=6,"too many candidates")
    except (ValueError,KeyError,TypeError) as exc:
        return dict(state="invalid",error=str(exc),definitions=[],rejected=[])
    counts = Counter(d["temporary_id"] for d in batch if isinstance(d,dict) and text(d.get("temporary_id")))
    definitions, rejected = [], []
    for i,d in enumerate(batch):
        try:
            definitions.append(candidate(d,counts,index))
        except (ValueError,KeyError,TypeError) as exc:
            rejected.append(dict(index=i,candidate=d,reason=str(exc)))
    state = "ok" if definitions else ("quarantined" if batch else "empty")
    return dict(state=state,definitions=definitions,rejected=rejected)


def attributes(rows, definitions):
    ids = {d["temporary_id"] for d in definitions}
    keys = [r.get("attribute") if isinstance(r,dict) else None for r in rows]
    require(len(ids)==len(definitions)==len(keys) and all(map(text,keys))
            and len(set(keys))==len(keys),"duplicate or missing attribute")
    if set(keys)==ids:
        return "canonical",{k:k for k in ids}
    names = {d["proposed_name"]:d["temporary_id"] for d in definitions}
    require(len(names)==len(ids) and all(map(text,names)) and not ids.intersection(names)
            and names.keys()==set(keys),"not a complete unambiguous name set")
    return "exact_name",names


def transfer(record, definitions, event):
    vocab = {d["temporary_id"]:d["vocabulary"] for d in definitions}
    mapping = None
    try:
        require(not event.get("error"),event.get("error"))
        rows = response(event,"rows")
        mapping, ids = attributes(rows,definitions)
        verified = []
        for r in rows:
            fields = {"obs","attribute","status","value","ref","reason"}
            require(set(r) in (fields,fields|{"quote_start"}),"invalid row fields")
            require(r["obs"]==record["obs"] and text(r["reason"]),"wrong observation or empty reason")
            key = ids[r["attribute"]]
            if r["status"]=="unknown":
                require(r["value"] is None and r["ref"] is None and "quote_start" not in r,
                        "unsupported assertion")
                citation = None
            else:
                require(r["ref"]==record["ref"],"wrong reference")
                citation = span(record["text"],r)
                expected = "known" if r["value"] in vocab[key] else "novel"
                require(r["status"]==expected,"vocabulary mismatch")
            verified.append(dict(obs=r["obs"],attribute=key,status=r["status"],value=r["value"],
                                 ref=r["ref"],reason=r["reason"],span=citation))
        return dict(state="ok",mapping=mapping,rows=verified)
    except (ValueError,TypeError,KeyError) as exc:
        reason = str(exc) or "invalid response"
        rows = [dict(obs=record["obs"],attribute=k,status="error",value=None,ref=None,span=None,
                     reason=reason) for k in vocab]
        return dict(state="transport_error" if event.get("error") else "invalid",
                    error=reason,mapping=mapping,rows=rows)


def project(definitions, arm):
    require(arm in ("brief","full"),"unknown arm")
    fields = BRIEF if arm=="brief" else FULL
    return [{k:d[k] for k in fields} for d in definitions]


def prompt_for(prompts, task):
    if task["stage"]=="discovery":
        require(set(task)=={"stage","records"} and len(task["records"])==6,"invalid discovery input")
        records = task["records"]
        prompt = prompts.discovery(records)
    else:
        require(set(task)=={"stage","definitions","record"},"unexpected transfer input")
        batch,arm = task["definitions"],task["stage"]
        require(batch and project(batch,arm)==batch,"unexpected definition fields")
        records = [task["record"]]
        prompt = prompts.transfer(batch,records[0],arm)
    require(all(set(r)=={"obs","ref","text"} and all(map(text,r.values())) for r in records),
            "unexpected source fields")
    return prompt


def mock(task):
    """Deliberately non-semantic partial anchors, for exercising the interface only."""
    if task["stage"]=="discovery":
        values = []
        for r in task["records"]:
            value = next((c for c in r["text"] if text(c) and c not in {v["value"] for v in values}),None)
            if value:
                values.append(dict(obs=r["obs"],ref=r["ref"],value=value,quote_start=r["text"].index(value)))
            if len(values)==2:
                break
        obj = dict(definitions=[dict(temporary_id="Demo",proposed_name="配線確認用の文字",
                 subject="入出力試験",definition="引用位置の確認用に文字を抜き出す",
                 extract_when="文字がある場合",exclude=["空白"],values=values)])
    else:
        record = task["record"]
        obj = dict(rows=[dict(obs=record["obs"],attribute=d["temporary_id"],value=None,ref=None,
                              status="unknown",reason="模擬応答のため意味判定なし") for d in task["definitions"]])
    return dict(body=encode(obj).decode(),finish="stop",id=None,tokens=None)


def evaluate(task, event):
    if task["stage"]=="discovery":
        return discover(task["records"],event)
    return transfer(task["record"],task["definitions"],event)


if __name__=="__main__":
    # Invoked once, in a fresh directory containing only this module and prompts.
    sys.path.insert(0,str(Path.cwd()))
    import prompts
    task = decode(sys.stdin.buffer.read().decode())
    prompt = prompt_for(prompts,task)
    request = encode(dict(temperature=0,messages=[dict(role="user",content=prompt)]))
    h = sha256(request).hexdigest()
    event = mock(task)
    sys.stdout.buffer.write(encode(dict(pid=os.getpid(),prompt=prompt,request_sha256=h,response=event,
                                        result=evaluate(task,event))))
