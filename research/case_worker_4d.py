"""One stage or one workbook and one policy per process."""
import base64
from hashlib import sha256
from phase4_io import FLAGS, fields, check, text
from case_history_4d import advance, restore, preview
from case_sources_4d import observe
from case_decision_4d import decide, empty
from case_scope_4d import POLICIES

REQUEST = "case_id source_id lot_id source_sha256 knowledge_as_of"
BASE = "action state head"


def validate(job):
    action = job["action"]
    if action=="restore":
        fields(job,BASE)
    elif action=="advance":
        fields(job,BASE+" event commit")
        event = job["event"]
        stage = len(job["state"]["events"])
        keys = ("scope selector" if stage<3 else "kind target_event_id" if stage==3
                else "kind scope new_rule_id limit_nm replaces")
        fields(event,"event_id synthetic "+keys)
        check(event["synthetic"] is True and all(text(v) for k,v in event.items() if k!="synthetic"),
              "event values")
        check(job["commit"] is None or text(job["commit"]),"commitment")
    else:
        fields(job,BASE+" policy request workbook")
        check(action=="predict" and job["policy"] in POLICIES,"action")
        req = job["request"]
        fields(req,REQUEST)
        check(all(text(x) for x in req.values()) and req["knowledge_as_of"]==job["state"]["stage"],"request")
        check(text(job["workbook"]),"workbook encoding")
        data = base64.b64decode(job["workbook"],validate=True)
        check(sha256(data).hexdigest()==req["source_sha256"],"source substitution")
    return restore(job["state"],job["head"])


def predict(job):
    state = validate(job)
    action = job["action"]
    if action!="predict":
        if action=="advance":
            state = advance(state,job["event"],job["head"],job["commit"])
        return dict(FLAGS,state=state,next=preview(state))

    req = job["request"]
    row = empty(req["case_id"],state,job["policy"])
    data = base64.b64decode(job["workbook"],validate=True)
    try:
        book = observe(data)
    except Exception as exc:
        return dict(row,execution_status="error",entry="error",trace=dict(error=type(exc).__name__),
                    source_refs=dict(request=req))
    check(all(book[k]==req[k] for k in ("case_id","source_id","lot_id")),"request substitution")
    # The record time of the same document need not change when knowledge is revised.
    book["document_knowledge_as_of"] = book["knowledge_as_of"]
    book["knowledge_as_of"] = req["knowledge_as_of"]
    return decide(book,state,job["policy"])
