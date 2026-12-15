"""DM-HOME-EVAL-1.1-R1. No filesystem, persistence, scoring or model client."""
import base64
from copy import deepcopy
from hashlib import sha256
import re
import time
from io import BytesIO
from zipfile import ZipFile
from xml.etree import ElementTree as ET

from case_decision_4d import decide,quantity
from case_history_4d import apply
from case_scope_4d import initial,expand,DOMAIN
from case_sources_4d import observe,read_sheets
from phase4_io import FLAGS,check,fields,digest,text

MODES=("E0","E1","E2")
UNITS={"nm":"nm","µm":"µm","μm":"µm","um":"µm"}
REASONS={
    "unconfirmed":"no_basis","withdrawn":"no_basis","no_valid_limit":"no_basis",
    "partial_head":"no_basis","unconfirmed_unanimous":"no_basis",
    "evidence_conflict":"conflict","conflict":"conflict","multiple_eligible":"multi",
    "missing":"missing","no_measurement":"missing","no_eligible":"no_rule",
    "revision_mismatch":"stale","stale":"stale","wrong_target":"out_of_scope",
    "out_of_scope":"out_of_scope","unknown_head":"out_of_scope",
    "unknown_eligibility":"incomplete","invalid_measurement":"incomplete",
    "representation_collision":"representation_collision",
}


def identity(value):
    check(type(value) is str and re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,95}",value),"ID")
    return value


def events(record):
    """Only an explicitly disclosed semantic record is accepted, never a future list."""
    fields(record,"synthetic source text event")
    check(record["synthetic"] is True and text(record["text"]) and text(record["source"]),"evidence")
    e=record["event"]
    check(type(e) is dict and e.get("synthetic") is True,"synthetic event")
    key=identity(e["event_id"])
    kind=e.get("kind")
    prefix="synthetic event_id "
    if "kind" not in e:
        fields(e,prefix+"scope selector")
    elif kind=="revoke":
        fields(e,prefix+"kind target_event_id")
        identity(e["target_event_id"])
    elif kind=="limit":
        fields(e,prefix+"kind scope limit_nm new_rule_id replaces")
        identity(e["new_rule_id"])
        identity(e["replaces"])
        check(quantity(e["limit_nm"],"nm") is not None,"invalid decimal")
    else:
        check(kind=="correct","event kind")
        fields(e,prefix+"kind scope selector target_event_id")
        return [dict(synthetic=True,event_id="~"+key,kind="revoke",target_event_id=identity(e["target_event_id"])),
                dict(synthetic=True,event_id=key,scope=e["scope"],selector=e["selector"])]
    return [e]


def replay(raw,scope=None):
    """E1 searches literal scope and source IDs. Scope=None materializes all scopes for E2."""
    s=initial()
    retrieved=[]
    for record in raw:
        batch=events(record)
        event=batch[-1]
        if scope is not None:
            if "scope" in event and scope not in expand(event["scope"]):
                continue
            if event.get("kind")=="revoke" and not any(
                r["event_id"]==event["target_event_id"] and scope in expand(r["scope"]) for r in s["rules"]):
                continue
        if len(batch)==2:
            check(any(r["event_id"]==batch[0]["target_event_id"] and r["scope"]==event["scope"]
                      for r in s["rules"]),"correction target")
        for e in batch:
            if scope and e.get("kind")=="limit":
                e=dict(e,scope=scope)
            s=apply(s,e)
        retrieved.append(event["event_id"])
    return s,retrieved


def snapshot(mode,raw):
    check(mode in MODES,"mode")
    memory=dict(mode=mode,seed=digest(initial()))
    if mode!="E0":
        memory["raw"]=deepcopy(raw)
        if mode=="E2":
            state,_=replay(raw)
            memory["state"]=state
            memory["dependencies"]={scope:dict(
                confirmations=[r["event_id"] for r in state["rules"] if scope in expand(r["scope"])
                               and r["event_id"] not in state["withdrawn"]],
                limit=state["limits"][scope].get("event_id","L1")) for scope in DOMAIN}
        else:
            for record in raw:
                events(record)
    return memory


def validate(job):
    fields(job,"mode id session case sha workbook memory version")
    mode=job["mode"]
    check(mode in MODES,"mode")
    for k in ("case","id","session"):
        identity(job[k])
    memory=job["memory"]
    fields(memory,{"E0":"mode seed","E1":"mode seed raw","E2":"mode seed raw state dependencies"}[mode])
    check(memory["seed"]==digest(initial()) and memory["mode"]==mode and
          digest(memory)==job["version"],"snapshot mismatch")
    data=base64.b64decode(job["workbook"],validate=True)
    check(sha256(data).hexdigest()==job["sha"],"source substitution")
    return data


def common_answer(decision,state,book):
    if decision["numeric"] is None:
        reason=REASONS[decision["hold_reason"]]
        if decision["hold_reason"]=="invalid_measurement" and any(
                m["unit"] not in UNITS for m in book["measurements"]):
            reason="invalid_unit"
        return "UNKNOWN",reason,None
    chosen,=[m for m in book["measurements"] if m["id"]==decision["selected_observation_id"]]
    note=chosen["notes"][0]
    check(note["key"]==chosen["key"] and note["raw"]==note["quote"] and
          note["sha256"]==book["source_sha256"],"citation")
    scope=decision["scope"]
    limit=state["limits"][scope]
    valid={r["event_id"] for r in state["rules"] if scope in expand(r["scope"])
           and r["event_id"] not in state["withdrawn"]}
    paths=[]
    for path in decision["support_sets"]:
        ids=[s[len("confirmation:"):] for s in path if s.startswith("confirmation:")]
        check(ids and set(ids)<=valid and "rule:"+limit["rule_id"] in path,"invalid path")
        ids.append(limit.get("event_id","L1"))
        check(len(ids)==len(set(ids)),"duplicate path ID")
        paths.append(sorted(ids))
    check(paths and decision["grounded"],"unsubstantiated decision")
    return decision["numeric"]["result"],None,dict(cell=chosen["cell"],value=chosen["value"],
             unit=chosen["unit"],limit=decision["limit_nm"],rule=limit["rule_id"],
             margin=decision["numeric"]["margin_nm"],note=note["cell"],quote=note["raw"],paths=sorted(paths))


def read_original(data):
    """The public 13-row layout omits the optional blank clock field.

    Supply it only in memory. Rebind provenance to the exact input bytes.
    """
    meta=read_sheets(data)["案件"]
    if any(v=="knowledge_as_of" for a,v in meta.items() if a.startswith("A")):
        return observe(data),"empty_field"
    check({a for a in meta if a.startswith("A")}=={f"A{i}" for i in range(1,14)} and
          "B14" not in meta,"case layout")
    buf=BytesIO()
    with ZipFile(BytesIO(data)) as src, ZipFile(buf,"w") as dst:
        sheet,=[s for s in ET.fromstring(src.read("xl/workbook.xml")).iterfind(".//{*}sheet")
                if s.attrib["name"]=="案件"]
        ref,=[v for k,v in sheet.attrib.items() if k.endswith("}id")]
        target,=[e.attrib["Target"] for e in ET.fromstring(src.read("xl/_rels/workbook.xml.rels"))
                 if e.attrib["Id"]==ref]
        path=target[1:] if target.startswith("/") else "xl/"+target
        for name in src.namelist():
            xml=src.read(name)
            if name==path:
                root=ET.fromstring(xml)
                parent=root.find(".//{*}sheetData")
                ns=parent.tag[:-len("sheetData")]
                row=ET.SubElement(parent,ns+"row",r="14")
                cell=ET.SubElement(row,ns+"c",r="A14",t="inlineStr")
                ET.SubElement(ET.SubElement(cell,ns+"is"),ns+"t").text="knowledge_as_of"
                xml=ET.tostring(root,encoding="utf-8")
            dst.writestr(name,xml)
    view=buf.getvalue()
    before=read_sheets(data)
    before["案件"]["A14"]="knowledge_as_of"
    check(read_sheets(view)==before,"document drift")
    book=observe(view)
    pin=sha256(data).hexdigest()
    book["source_sha256"]=pin
    for m in book["measurements"]+book["references"]:
        m.update(sha256=pin,id=digest([pin,m["cell"]]))
        for n in m.get("notes",[])+m.get("rejected_notes",[]):
            n["sha256"]=pin
    return book,"external_only"


def predict(job):
    begin=time.perf_counter()
    data=validate(job)
    meta={k:job[k] for k in ("id","mode","session","version","sha")}
    mode=job["mode"]
    memory=job["memory"]
    raw=memory.get("raw",[])
    audit=dict(FLAGS,**meta,case_id=job["case"],raw_sha256=digest(raw),
               observations=[],used_ids=[],retrieved=[],failure=None,question=None,
               memory_reads=list(memory),memory_writes=[],inferences=0,external_requests=0,
               tools=["observe"],route={"E0":"reset","E1":"raw_scope_lookup","E2":"restored_graph"}[mode])
    stage="read"
    try:
        book,audit["time_origin"]=read_original(data)
        check(book["case_id"]==job["case"],"case identity")
        check(book["knowledge_as_of"]=="","unexpected embedded knowledge")
        scope="".join(book[k] for k in ("purpose","family","mode","head"))
        audit.update(scope=scope,source_id=book["source_id"],source_revision=book["source_revision"],
                     format_revision=book["format_revision"],lot=book["lot_id"],
                     observations=book["measurements"],references=book["references"])
        stage="knowledge"
        if mode=="E2":
            state=memory["state"]
            index=memory["dependencies"].get(scope,{})
            audit["dependencies"]=index
            audit["retrieved"]=sorted(set(index.get("confirmations",[])+([index["limit"]] if index else [])))
        elif mode=="E1" and scope in DOMAIN:
            state,audit["retrieved"]=replay(raw,scope)
        else:
            state=initial()
        audit["evidence"]=[r for r in raw if r["event"]["event_id"] in audit["retrieved"]]
        normalized=deepcopy(book)
        for m in normalized["measurements"]:
            m["unit"]=UNITS.get(m["unit"],m["unit"])
        stage="decision"
        audit["tools"].append("decide_D")
        result=decide(normalized,state,"D")
        for m,v in zip(book["measurements"],result["eligibility"]):
            m["eligibility"]=v
        audit.update(detail=result["hold_reason"],scope_status=result["scope_status"],
                     eligibility=result["eligibility"],support_sets=result["support_sets"],
                     knowledge_stage=state["stage"],rule_refs=result["rule_refs"])
        status,reason,answer=common_answer(result,state,book)
        if answer:
            audit["used_ids"]=sorted({k for p in answer["paths"] for k in p})
        if status=="UNKNOWN":
            audit["question"]=dict(scope=scope,reason=reason,sent=False)
    except Exception as exc:
        status,reason,answer="ERROR",stage+"_error",None
        audit["failure"]=dict(stage=stage,exception=type(exc).__name__)
    audit["seconds"]=time.perf_counter()-begin
    return dict(row=dict(meta,decision=status,reason=reason,answer=answer),audit=audit)
