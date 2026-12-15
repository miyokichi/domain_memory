"""Scope-bound confirmations. A path is a conjunction, alternative paths are disjunctive."""
from phase4_io import FLAGS,check,digest,fields,text


def methods(values):
    check(isinstance(values,list) and all(map(text,values)) and len(values)==len(set(values)),"bad set")
    return tuple(sorted(values))


def validate_fact(row):
    fields(row,"id methods answer ref")
    check(text(row["id"]) and text(row["ref"]) and row["answer"] in ("include","exclude"),"bad provenance")
    methods(row["methods"])


def root(job):
    scope=job["scope"]
    fields(scope,"purpose rule_id revision scope product process line item form form_revision subject definition effective_on parent")
    check(all(map(text,scope.values())),"bad scope")
    facts=job["confirmations"]
    for r in facts:validate_fact(r)
    check(len({r["id"] for r in facts})==len(facts),"duplicate ID")
    obj=dict(FLAGS,scope=scope,known=methods_list(job["known_symbols"]),facts=sorted(facts,key=lambda r:r["id"]),
             events=[],previous=None)
    return dict(obj,head=digest(obj))


def methods_list(values):
    return list(methods(values))


def current(s,scope,head):
    check(s["head"]==head==digest({k:v for k,v in s.items() if k!="head"}) and s["scope"]==scope,
          "stale or foreign snapshot")


def active(s):
    withdrawn={e["target"] for e in s["events"] if e["type"]=="withdraw"}
    facts=[*s["facts"],*[e["row"] for e in s["events"] if e["type"]=="direct"]]
    return ([r for r in facts if r["id"] not in withdrawn],
            [e for e in s["events"] if e["type"]=="confirm_substitution" and e["event_id"] not in withdrawn])


def advance(s,e,expected):
    current(s,s["scope"],expected)
    base="sequence event_id type scope_ref ref quote"
    check(isinstance(e,dict) and all(text(e.get(k)) for k in base.split()[1:]),"missing provenance")
    check(e["scope_ref"]=="common/"+s["scope"]["purpose"],"purpose")
    key=e["event_id"]
    for prior in s["events"]:
        if key==prior["event_id"]:
            check(digest(e)==digest(prior),"ID collision")
            return s
    check(type(e["sequence"]) is int and e["sequence"]==len(s["events"])+1,"event order")
    check(key not in {r["id"] for r in s["facts"]},"confirmation collision")
    facts,subs=active(s)
    if e["type"]=="withdraw":
        fields(e,base+" target")
        check(e["target"] in {r["id"] for r in facts}|{r["event_id"] for r in subs},"unknown or revoked target")
    elif e["type"]=="direct":
        fields(e,base+" row")
        validate_fact(e["row"])
        check(key==e["row"]["id"],"inconsistent ID")
    else:
        fields(e,base+" from to cofactor_sets direction requires_complete preserve")
        check(e["type"]=="confirm_substitution" and e["direction"]=="forward" and
              e["requires_complete"] is True and e["preserve"]=="entry","invalid substitution")
        a,b=e["from"],e["to"]
        check(text(a) and text(b) and a!=b and isinstance(e["cofactor_sets"],list),"invalid edge")
        sets=[methods(v) for v in e["cofactor_sets"]]
        check(sets and len(set(sets))==len(sets) and all(a not in c and b not in c for c in sets),"cofactor")
        reachable={b}
        for _ in subs:
            reachable.update([r["to"] for r in subs if r["from"] in reachable])
        check(a not in reachable,"cycle")
    obj=dict(s,previous=expected,events=s["events"]+[e])
    del obj["head"]
    return dict(obj,head=digest(obj))


def confirm(s,key,ms,answer):
    row=dict(id=key,methods=ms,answer=answer,ref="synthetic/"+key)
    return advance(s,dict(sequence=len(s["events"])+1,event_id=key,type="direct",row=row,
                          scope_ref="common/"+s["scope"]["purpose"],quote=answer,ref=row["ref"]),s["head"])


def status(entry,gap=False,failed=False):
    return ("error" if failed else "hypothesis_gap" if gap else
            "insufficient_evidence" if entry=="unknown" else entry)


def path_vote(s,ms,analysis=False,excluded=()):
    target=set(methods(ms))
    facts,subs=active(s)
    paths=[]
    similar=[]
    known=set(s["known"])
    signature=lambda x:(x&known,len(x-known))
    def add(row,via=None):
        ids=[row["id"]]
        refs=[row["ref"]]
        if via:
            ids.append(via["event_id"])
            refs.append(via["ref"])
        paths.append(dict(answer=row["answer"],ids=ids,refs=refs))
    if target.intersection(excluded):
        return dict(entry="out_of_scope",analysis_prediction=None,paths=[],similar=[])
    for r in facts:
        source=set(r["methods"])
        if source==target:add(r)
        if analysis and signature(source)==signature(target):
            similar.append(dict(id=r["id"],answer=r["answer"]))
        for e in subs:
            for c in e["cofactor_sets"]:
                if source==set(c)|{e["from"]} and target==set(c)|{e["to"]}:
                    add(r,e)
    conclusions={p["answer"] for p in paths}
    guesses={r["answer"] for r in similar}
    return dict(entry=next(iter(conclusions)) if len(conclusions)==1 else
                "evidence_conflict" if conclusions else "unknown",
                analysis_prediction=(next(iter(guesses)) if len(guesses)==1 else "unknown") if analysis else None,
                paths=paths,similar=similar)
