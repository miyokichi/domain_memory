"""Synthetic-only, append-only history for the household CLI."""
from contextlib import contextmanager
from datetime import datetime,timezone
from hashlib import sha256
import re
import sqlite3

from case_decision_4d import decide, quantity
from case_excel_4d import workbook
from case_history_4d import apply
from case_scope_4d import DOMAIN, expand, initial
from case_sources_4d import observe
from home_cli import document
from phase4_io import ROOT, FLAGS, canonical, check, digest, parse

BASE = ROOT/"results"/"home_db"
# Each tuple is (source template, lot, head, bottom measurement, bottom first).
CATALOG = {"A01":("unconfirmed","TEST-31","1","201",False),
           "A02":("unconfirmed","TEST-32","1","199",True),
           "A03":("unconfirmed","TEST-33","2","205",False),
           "U01":("moved","TEST-34","1","207",False),
           "V01":("unknown-version","TEST-35","1","205",True)}
SCHEMA = "DM-HOME-1.0"


def now():
    return datetime.now(timezone.utc).isoformat()


def synthetic(cid):
    sample,lot,head,value,reverse = CATALOG[cid]
    base = observe(document(sample,"U" if cid=="U01" else "P"))
    from case_sources_4d import META
    meta = {k:base[k] for k in META.split()}
    meta.update(case_id=cid,lot_id=lot,source_id="SYN-"+cid,head=head)
    version = meta["source_revision"]
    rows,notes = [],[]
    for m in base["measurements"]:
        mark=m["key"]["mark"]
        rows.append([lot,version,"実測","CD",value if mark=="Y" else m["value"],"nm",mark])
        notes.append([lot,version,mark,m["notes"][0]["raw"]])
    if reverse:
        rows.reverse()
    def ref(role,n):
        return [lot,version,role,"CD",n,"nm",""]
    return workbook(dict(meta=meta,rows=[ref("設計値","240"),*rows,ref("ターゲット","220"),
                                         ref("規定下限表示","200")],notes=notes,reverse=False))


@contextmanager
def session(profile):
    check(re.fullmatch("[A-Za-z0-9_-]{1,48}",profile),"profile")
    folder=BASE/profile
    path=folder/"synthetic.sqlite3"
    check(path.resolve()==path,"profile redirection")
    folder.mkdir(parents=True,exist_ok=True)
    new=not path.exists()
    if new:
        path.touch(exist_ok=False)
    check(path.is_file() and path.stat().st_nlink==1,"profile file")
    c=sqlite3.connect(path,timeout=5)
    try:
        c.execute("pragma trusted_schema=off")
        c.execute("begin immediate")
        if new:
            c.execute("create table identity(protocol text,seed text)")
            c.execute("insert into identity values (?,?)",(SCHEMA,digest(initial())))
            c.execute("create table docs(id text primary key,data blob,sha text,registered text)")
            c.execute("create table changes(seq integer primary key,record blob,sha text)")
            c.execute("create table reports(id integer primary key,record blob,sha text)")
        check(c.execute("select * from identity").fetchall()==[(SCHEMA,digest(initial()))],"profile schema")
        yield c
        c.commit()
    except Exception:
        c.rollback()
        if new:
            c.close()
            if path.stat().st_size==0:
                path.unlink()
        raise
    finally:
        c.close()


def register(c,ids):
    added=[]
    for cid in ids:
        check(cid in CATALOG,"unregistered sample")
        if c.execute("select 1 from docs where id=?",(cid,)).fetchone():
            source(c,cid)
            continue
        data=synthetic(cid)
        c.execute("insert into docs values (?,?,?,?)",(cid,data,sha256(data).hexdigest(),now()))
        added.append(cid)
    return added


def source(c,cid):
    row=c.execute("select data,sha from docs where id=?",(cid,)).fetchone()
    check(row and sha256(row[0]).hexdigest()==row[1],"missing or changed workbook")
    book=observe(row[0])
    check(cid in CATALOG and book["case_id"]==cid and book["source_id"]=="SYN-"+cid
          and book["lot_id"]==CATALOG[cid][1],"wrong business key")
    return book


def chain(c,table):
    check(table in ("changes","reports"),"table")
    previous=SCHEMA
    for i,(num,raw,pin) in enumerate(c.execute("select * from "+table+" order by 1"),1):
        rec=parse(raw)
        check(i==num and previous==rec["parent"] and digest(rec)==pin,"history mismatch")
        yield rec,pin
        previous=pin


def append(c,table,payload):
    prior=c.execute("select sha from "+table+" order by rowid desc limit 1").fetchone()
    record=dict(FLAGS,parent=prior[0] if prior else SCHEMA,recorded_at=now(),**payload)
    return c.execute("insert into "+table+"(record,sha) values (?,?)",
                     (canonical(record),digest(record))).lastrowid


def knowledge(c):
    state=initial()
    last={}
    for rec,_ in chain(c,"changes"):
        check(rec["before"]==digest(state),"stale revision")
        for event in rec["events"]:
            state=apply(state,event)
        check(rec["after"]==digest(state),"knowledge drift")
        last=rec["impact"]
    return state,last


def inspect(book,state):
    row=decide(dict(book,knowledge_as_of=state["stage"]),state,"D")
    check(row["numeric"] is None or (row["grounded"] and row["support_sets"]),"no evidence")
    return row


def plan(state,action,target,value=None):
    first=len(state["events"])+1
    events=[]
    def add(**kw):
        events.append(dict(event_id=f"E{first+len(events)}",synthetic=True,**kw))
    if action in ("correct","revoke"):
        old=next((r for r in state["rules"] if r["event_id"]==target),None)
        check(old and target not in state["withdrawn"],"inactive confirmation")
        add(kind="revoke",target_event_id=target)
        target=old["scope"]
    if action in ("confirm","correct"):
        add(scope=target,selector=value)
    elif action=="revise":
        ids={state["limits"][scope]["rule_id"] for scope in expand(target)}
        check(len(ids)==1 and quantity(value,"nm") is not None,"inconsistent previous version or unit")
        add(kind="limit",scope=target,limit_nm=value,new_rule_id=f"HOME-L{first+1}",replaces=ids.pop())
    else:
        check(action=="revoke" and value is None,"action")
    updated=state
    for e in events:
        updated=apply(updated,e)
    return updated,events


def change(c,action,target,value=None):
    state,_=knowledge(c)
    updated,events=plan(state,action,target,value)
    impact={}
    for (cid,) in c.execute("select id from docs order by id"):
        book=source(c,cid)
        scope="".join(book[k] for k in ("purpose","family","mode","head"))
        if scope not in DOMAIN:
            continue
        def projection(s):
            row=inspect(book,s)
            return {k:row[k] for k in ("numeric","selected_cell","measurement_nm","limit_nm","hold_reason",
                                       "rule_refs","support_sets","scope","scope_status")}
        before,after=projection(state),projection(updated)
        if before!=after:
            impact[cid]=dict(before=before,after=after)
    rec=dict(before=digest(state),after=digest(updated),events=events,impact=impact,action=action)
    append(c,"changes",rec)
    return rec


def identify(text,count):
    ids=list(dict.fromkeys(re.findall(r"(?<![A-Z0-9])[A-Z][0-9]{2}(?![A-Z0-9])",text.upper())))
    check(len(ids)==count and set(ids)<=CATALOG.keys(),"specify the requested number of synthetic IDs")
    return ids


def question(row):
    why=row["hold_reason"]
    if not why:
        return None
    if why in ("unconfirmed","withdrawn","evidence_conflict"):
        return f'{row["scope"]} の使用位置と有効な確認記録を確認してください。'
    return f'資料版、照合キー、原文を確認してください（{why}）。'


def answer(c,text,agent="off",count=1):
    ids=identify(text,count)
    state,_=knowledge(c)
    rows={cid:inspect(source(c,cid),state) for cid in ids}
    trace=None
    if agent!="off":
        from home_bridge import run_jobs
        from home_advisor import MODEL
        books={cid:c.execute("select data from docs where id=?",(cid,)).fetchone()[0] for cid in ids}
        if agent==MODEL:
            with (BASE/"initial_request_03.reserved").open("x",encoding="ascii") as lock:
                lock.write(now())
        trace=run_jobs(ids,state,books,agent)
        check(knowledge(c)[0]==state,"knowledge changed before commit")
        final=trace.get("final_answer",{})
        trace["verified"]=trace.get("status")=="ok" and all(
            final.get(cid,{}).get("decision_sha256")==digest(row) for cid,row in rows.items())
    results=[]
    for _ in chain(c,"reports"):
        pass
    for row in rows.values():
        report=dict(decision=row,question=question(row),agent=trace)
        index=append(c,"reports",dict(report=report))
        results.append(dict(report,history_id=index))
    return results[0] if count==1 else results


def history(c,index=None):
    rows=[]
    for i,(record,pin) in enumerate(chain(c,"reports"),1):
        report=record["report"]
        r=report["decision"]
        if i==index:
            return dict(report,history_id=i)
        rows.append(dict(id=i,case_id=r["case_id"],snapshot=r["snapshot_id"],numeric=r["numeric"],
                         reason=r["hold_reason"],recorded_at=record["recorded_at"],sha256=pin))
    check(index is None,"unknown history ID")
    return rows
