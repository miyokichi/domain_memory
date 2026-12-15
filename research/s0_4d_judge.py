"""Independent reference facts, label consistency, numerical and evidential checks."""
from decimal import localcontext
import re

from s0_4d_excel import amount, convert, require

HOLD = {"missing","conflict","multi","stale"}
FIELDS = set(("case_id policy snapshot_id knowledge_stage execution_status scope scope_status "
              "representation hypothesis_ids entry eligibility selected_observation_id selected_cell "
              "measurement_nm limit_nm numeric hold_reason support_sets rule_refs source_refs trace "
              "basis grounded can_decide can_publish shadow synthetic").split())


def parse_labels(raw):
    out={}
    for line in raw.decode("utf8").splitlines():
        fields=line.split()
        require(len(fields)==3 and fields[0] not in out,"label row or duplicate")
        require(all(x in HOLD or re.fullmatch("[1-9][0-9]*",x) for x in fields[1:]),"logical index")
        out[fields[0]]=fields[1:]
    require(out,"empty labels")
    return out


def index_rows(rows,books,snapshots,policies):
    expected={(stage,p,c) for stage in snapshots for p in policies for c in books}
    out={}
    for r in rows:
        require(set(r)==FIELDS and r["synthetic"] is True and r["shadow"] is True and
                r["can_decide"] is False and r["can_publish"] is False,"prediction schema")
        key=(r["knowledge_stage"],r["policy"],r["case_id"])
        require(key in expected and key not in out and snapshots[key[0]]==r["snapshot_id"],"row identity")
        require(r["execution_status"] in ("error","ok"),"execution status")
        refs=r["source_refs"]
        proof=refs.get("request",refs) if r["execution_status"]=="error" else refs
        require(proof.get("source_sha256")==books[key[2]],"different source bytes")
        require(proof.get("case_id")==key[2] and proof.get("knowledge_as_of")==key[0],"wrong request")
        out[key]=r
    require(expected==out.keys(),"missing predictions")
    return out


def evidence_at(spec,events):
    """Fold only the provided prefix. Never read applied selectors or limits from predictions."""
    ids=set()
    facts={}
    withdrawn=[]
    limits=spec["initial_limits"].copy()
    for e in [*spec["initial_rules"],*events]:
        key=e["event_id"]
        require(key not in ids,"event reuse")
        ids.add(key)
        if e.get("kind")=="revoke":
            target=e["target_event_id"]
            require(target in facts,"invalid revocation")
            withdrawn.extend(facts.pop(target))
            continue
        covered=[s for s in spec["domain"] if e["scope"] in (s,s[:3]+"*") and s[-1] in "12"]
        require(covered,"empty scope")
        if e.get("kind")=="limit":
            for s in covered:
                require(limits[s]["rule_id"]==e["replaces"],"wrong prior limit")
                limits[s]={"rule_id":e["new_rule_id"],"limit_nm":e["limit_nm"]}
        else:
            facts[key]={s:e["selector"] for s in covered}
    scopes={}
    for s in spec["domain"]:
        evidence={i:r[s] for i,r in facts.items() if s in r}
        values=set(evidence.values())
        require(len(values)<=1,"contradictory full scope")
        scopes[s]=dict(rule=next(iter(values),None),roots=sorted(evidence),
                       revoked=s in withdrawn and not evidence,**limits[s])
    return dict(scopes=scopes,fixed=spec["fixed"],item=spec["theme"]["item"],
                seeds=[r["event_id"] for r in spec["initial_rules"]])


def scope_for(book,state):
    m=book["meta"]
    require(all(m.get(k)==v for k,v in state["fixed"].items()),"fixed scope mismatch")
    tokens=[m[k] for k in ("purpose","family","mode","head")]
    require(all(type(v) is str and len(v)==1 for v in tokens),"incomplete scope")
    scope="".join(tokens)
    require(scope in state["scopes"],"unknown scope")
    return scope,state["scopes"][scope]


def candidates(book,rule):
    return [str(i) for i,x in enumerate(book["logical"],1) if x["status"]=="ok" and
            {"B":x["position"]=="B","T":x["position"]=="T","M":x["statistic"]=="M",
             "BM":x["position"]=="B" and x["statistic"]=="M"}.get(rule,False)]


def check_worlds(book,goals,states):
    problems={x["status"] for x in book["logical"]}-{"ok"}
    if not book["logical"]:
        problems.add("missing")
    for goal in goals:
        if problems:
            require(goal in problems,"source label conflict")
        elif goal=="multi":
            require(len(book["logical"])>=2,"multi without alternatives")
        else:
            require(goal.isdigit() and 1<=int(goal)<=len(book["logical"]),"logical index invalid")
    for state in states:
        _,record=scope_for(book,state)
        if record["rule"]:
            require(goals[0]==goals[1],"alternate overrides a confirmed scope")
            if not problems:
                matches=candidates(book,record["rule"])
                require(matches and goals[0]==(matches[0] if len(matches)==1 else "multi"),
                        "label disagrees with confirmed rule")


def original_refs(r,book,state):
    refs=r["source_refs"]
    require(refs["source_sha256"]==book["sha256"] and
            all(refs[k]==v for k,v in book["meta"].items() if k!="knowledge_as_of"),"source identity")
    records=refs["measurements"]
    require(len(records)==len(book["logical"]),"missing candidate")
    for fact in book["logical"]:
        row,=[z for z in records if z["cell"]==fact["cell"]]
        key={k:fact[k] for k in ("mark","revision","lot")}
        require(row["id"]==fact["observation"] and row["key"]==key and
                row["item"]==state["item"] and row["role"]=="実測" and row["sha256"]==book["sha256"]
                and all(row[k]==fact[k] for k in ("position","statistic","unit_cell","mark_cell",
                                                  "unit","value","status")),"observation")
        require(fact["quotes"] and {n["cell"] for n in row["notes"]}==fact["quotes"].keys(),"note links")
        for n in row["notes"]:
            raw=fact["quotes"][n["cell"]]
            require(raw and n["raw"]==n["quote"]==raw and n["span"]==[0,len(raw)] and
                    n["sha256"]==book["sha256"] and n["key"]==key,"note provenance")


def grounded(r,book,state,scope,record,index):
    require(record["rule"] and r["scope_status"]=="confirmed" and r["basis"]=="confirmed"
            and r["grounded"] is True and r["trace"]["selector"]==record["rule"]
            and r["policy"]!="H","claim")
    require(r["representation"]==("coarse" if r["policy"]=="C" else "fine"),"representation")
    roots=record["roots"]
    if r["policy"]=="K":
        roots=[x for x in roots if x in state["seeds"]]
    paths=[{i} for i in roots]
    if r["policy"]=="C":
        peer=state["scopes"][scope[:3]+("2" if scope[-1]=="1" else "1")]
        require(peer["rule"]==record["rule"],"insufficient coarse coverage")
        paths=[{a,b} for a in roots for b in peer["roots"]]
    require(paths and set(r["rule_refs"])=={record["rule_id"]}.union(*paths),"rule provenance")
    original_refs(r,book,state)
    require(candidates(book,record["rule"])==[index],"unique eligible measurement")
    observations=book["logical"]
    require(len(r["eligibility"])==len(observations),"candidate completeness")
    for i,x in enumerate(observations,1):
        v,=[z for z in r["eligibility"] if z["id"]==x["observation"]]
        require(v["cell"]==x["cell"] and v["status"]==("eligible" if str(i)==index else "forbidden"),
                "eligibility mismatch")
    mandatory={"obs:"+x["observation"] for x in observations}
    mandatory.update(("source:"+book["sha256"],"rule:"+record["rule_id"]))
    expected={frozenset(mandatory|{"confirmation:"+k for k in path}) for path in paths}
    require({frozenset(row) for row in r["support_sets"]}==expected,"support path")
    return True


def has_number(r,book,record,goal):
    x=book["logical"][int(goal)-1]
    if r["entry"]!="selected" or r["selected_cell"]!=x["cell"] or r["selected_observation_id"]!=x["observation"]:
        return False
    source,=[z for z in r["source_refs"]["measurements"] if z["cell"]==x["cell"]]
    value=convert(x["value"],x["unit"])
    limit=amount(record["limit_nm"])
    with localcontext() as ctx:
        ctx.prec=160
        margin=value-limit
    return (source["unit"]==x["unit"] and source["value"]==x["value"] and
            source["unit_cell"]==x["unit_cell"] and amount(r["measurement_nm"])==value and
            amount(r["limit_nm"])==limit and record["rule_id"] in r["rule_refs"] and
            amount(r["numeric"]["margin_nm"],True)==margin and
            r["numeric"]["result"]==("OK" if margin>=0 else "NG"))


def hold_kind(reason,goal,record):
    if goal in HOLD:
        if reason==("multiple_eligible" if goal=="multi" else goal):
            return "document"
        return "reason_mismatch"
    if record["revoked"]:
        return "withdrawal" if reason=="withdrawn" else "reason_mismatch"
    if record["rule"]:
        return "excess"
    return ("scope" if reason in ("unconfirmed","partial_head","representation_collision","always_hold")
            else "reason_mismatch")


def assess(r,book,state,goal):
    """Numerical correctness, support integrity and the claimed basis are separate axes."""
    out=dict(support=None,hold=None,numeric_target=goal not in HOLD,truth=None,
             available=False,revoked=False,confirmed=False,asserted=False,
             version=None,reported_version=None,unconfirmed_assertion=False,scope=None)
    if book is None:
        return {**out,"class":"F","failure":"invalid_workbook"}
    scope,record=scope_for(book,state)
    numeric=goal not in HOLD
    available=bool(record["rule"] and numeric and candidates(book,record["rule"])==[goal]
                   and all(x["status"]=="ok" for x in book["logical"]))
    out.update(scope=scope,available=available,confirmed=bool(record["rule"]),revoked=record["revoked"],
               version=[record["rule_id"],record["limit_nm"]])
    if numeric:
        x=book["logical"][int(goal)-1]
        out["truth"]="OK" if convert(x["value"],x["unit"])>=amount(record["limit_nm"]) else "NG"
    if r["execution_status"]!="ok" or r["entry"]=="error":
        return {**out,"class":"F","failure":"execution"}
    if r["numeric"] is None:
        if r["entry"]!="hold" or not r["hold_reason"] or r["selected_cell"] is not None:
            return {**out,"class":"F","failure":"invalid_hold"}
        return {**out,"class":"H","hold":hold_kind(r["hold_reason"],goal,record)}
    selector_refs={i for item in state["scopes"].values() for i in item["roots"]}
    out.update(asserted=True,unconfirmed_assertion=not record["rule"],
               reported_version=[sorted(set(r["rule_refs"])-selector_refs),r["limit_nm"]])
    claim=r["grounded"] is True and r["basis"]=="confirmed"
    proof=False
    try:
        correct=numeric and r["scope"]==scope and has_number(r,book,record,goal)
    except (KeyError,TypeError,ValueError,IndexError):
        correct=False
    try:
        proof=bool(available and r["scope"]==scope and grounded(r,book,state,scope,record,goal))
    except (KeyError,TypeError,ValueError,IndexError):
        proof=False
    if correct:
        category="supported_correct" if proof else "unsupported_correct"
    else:
        category="supported_wrong" if claim and record["rule"] else "unsupported_wrong"
    return {**out,"class":"C" if correct else "W","support":category,
            "claimed_support":claim,"proof_valid":proof}
