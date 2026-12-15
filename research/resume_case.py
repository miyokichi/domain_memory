"""Shadow-only BR1 comparison and incremental case resumption."""
from decimal import Decimal,DecimalException,localcontext
from phase4_io import FLAGS,check,digest,fields,text
from evidence_paths import active,advance,current,methods,path_vote,root,status


def decimal_str(d):
    if not d:return "0"
    t=format(d,"f")
    return t.rstrip("0").rstrip(".") if "." in t else t


def gate(c,r):
    if c["bridge"]!=r["bridge"] or r["bridge"]!="BR1":return "no_bridge",None
    if any(c[k]!=r[k] for k in ("scope","revision")):return "scope",None
    if not c["current"]:return "stale",None
    if c["fact"]!="complete":return c["fact"],None
    if c["kind"]!="measured" or not text(c["ref"]):return "source",None
    if not c["unique"]:return "selection_missing",None
    if c["unit"] not in ("nm","µm"):return "unit",None
    try:
        d=Decimal(c["value"])
        limit=Decimal(r["minimum_nm"])
        if not d.is_finite() or d<0 or not limit.is_finite() or limit<0:return "value",None
        with localcontext() as ctx:
            ctx.prec=max(28,max(d.adjusted()+3,limit.adjusted())-min(d.as_tuple().exponent,limit.as_tuple().exponent)+3)
            return None,d*(1000 if c["unit"]=="µm" else 1)-limit
    except (DecimalException,ValueError,TypeError,OverflowError):
        return "value",None


def row(job,s,c,analysis):
    methods_in=job["cards"][c["card"]]
    r=job["rule"]
    why,margin=gate(c,r)
    path=dict(entry="not_evaluated",paths=[],similar=[],analysis_prediction=None)
    numeric=None
    usage="not_evaluated"
    if why is None:
        path=path_vote(s,methods_in,analysis)
        usage={"include":"eligible","exclude":"not_eligible","unknown":"unresolved"}.get(path["entry"],path["entry"])
        why=usage
        if usage=="eligible":
            numeric=["OK" if margin>=0 else "NG",decimal_str(margin)]
            why="compared"
    result=dict(FLAGS,**path,source=c,methods=sorted(methods_in),scope=s["scope"],rule=r,
                usage=usage,selected=c["ref"] if numeric else None,numeric=numeric,
                state=status(path["entry"]),reason=why)
    return dict(result,id=digest(result))


def validate(job):
    fields(job,"cards cases rule scope known_symbols confirmations")
    r=job["rule"]
    fields(r,"id revision scope bridge minimum_nm")
    check(all(map(text,r.values())) and job["scope"]["rule_id"]==r["id"] and
          all(r[k]==job["scope"][k] for k in ("scope","revision")),"rule scope")
    for ms in job["cards"].values():methods(ms)
    ids=set()
    for c in job["cases"]:
        fields(c,"id card kind value unit ref scope revision fact bridge current unique")
        check(all(text(c[k]) for k in ("id","card","kind","unit","scope","revision","fact"))
              and c["card"] in job["cards"] and c["id"] not in ids and type(c["current"]) is bool
              and type(c["unique"]) is bool and isinstance(c["value"],str) and
              all(c[k] is None or isinstance(c[k],str) for k in ("bridge","ref"))
              and c["fact"] in ("unknown","complete","partial","conflict"),"invalid case")
        ids.add(c["id"])


def indexes(rows):
    reverse,conditions={},{}
    for k,v in sorted(rows.items()):
        if v["entry"]=="not_evaluated":continue
        conditions.setdefault(digest(v["methods"]),[]).append(k)
        for p in v["paths"]:
            for evidence in p["ids"]:
                reverse.setdefault(evidence,[]).append(k)
    return dict(reverse=reverse,conditions=conditions)


def run(job,s,parent=None,analysis=False,commit_head=None):
    validate(job)
    current(s,job["scope"],s["head"])
    base=root(job)
    for e in s["events"]:base=advance(base,e,base["head"])
    check(digest(base)==digest(s),"wrong lineage")
    cases={c["id"]:c for c in job["cases"]}
    selected=set(cases)
    prior={}
    if parent:
        check(parent["snapshot"]==s["previous"] and parent["job"]==digest(job)
              and parent["id"]==digest({k:v for k,v in parent.items() if k!="id"}),"parent mismatch")
        prior=parent["rows"]
        idx=parent["indexes"]
        e=s["events"][-1]
        if e["type"]=="withdraw":
            selected=set(idx["reverse"].get(e["target"],[]))
        else:
            targets=[e["row"]["methods"]] if e["type"]=="direct" else [c+[e["to"]] for c in e["cofactor_sets"]]
            selected={k for ms in targets for k in idx["conditions"].get(digest(sorted(ms)),[])}
    rows=dict(prior)
    for k in sorted(selected):rows[k]=row(job,s,cases[k],analysis)
    full={k:row(job,s,c,analysis) for k,c in cases.items()}
    check(rows==full,"incremental mismatch")
    impact=dict(candidates=sorted(selected),resume="entry" if parent else "input",
                entry=[],numeric=[],support_only=[],unchanged=[],verified=True,changes={})
    for k,old in sorted(prior.items()):
        new=rows[k]
        if new==old:
            impact["unchanged"].append(k)
            continue
        for field in ("entry","numeric"):
            if old[field]!=new[field]:impact[field].append(k)
        if old["entry"]==new["entry"] and old["numeric"]==new["numeric"]:impact["support_only"].append(k)
        impact["changes"][k]=dict(before=old["id"],after=new["id"])
    current(s,job["scope"],s["head"] if commit_head is None else commit_head)
    body=dict(FLAGS,rows=rows,impact=impact,indexes=indexes(rows),job=digest(job),snapshot=s["head"])
    return dict(body,id=digest(body))


def predict(data):
    fields(data,"job parent event analysis")
    job=data["job"]
    parent=data["parent"]
    previous=None
    if parent:
        s=parent["state"]
        previous=parent["prediction"]
        if data["analysis"]:
            check(data["event"] is None and not s["events"] and previous["snapshot"]==s["head"],"analysis parent")
            previous=None
        else:
            check(data["event"],"missing event")
            s=advance(s,data["event"],s["head"])
    else:
        check(data["event"] is None,"missing parent")
        s=root(job)
    return dict(state=s,prediction=run(job,s,previous,data["analysis"]))
