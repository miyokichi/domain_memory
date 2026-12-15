"""Single-trial planning. The only additional facts are replies already received."""
from phase4_io import check,digest,fields,text
from rule_space import feature,states,predict as rebuild


def select(policy,table,initial,spent,left,groups):
    if not table or not groups or left<=0:return None
    if policy=="reserve" and spent and left==1 and groups>=2:
        shared=[q for q in table if not initial[q]]
        if shared:return min(shared,key=lambda q:(table[q]["size"],q))
    best=min(table,key=lambda q:(-table[q]["power"],q))
    if table[best]["power"]:return best
    if policy!="split":return min(table,key=lambda q:(-initial[q],table[q]["size"],q))
    return None


def outcome(bits,i):
    votes={x[i] for x in bits}
    if len(votes)!=1:return dict(answer="hold",basis="disagreement" if votes else "no_candidate")
    return dict(answer="include" if "1" in votes else "exclude",basis="unanimous_hypothesis")


def restore(s,current,historical=False):
    if not historical:check(s["snapshot_id"]==current,"obsolete snapshot")
    return s["ids"]


def table_for(vectors,index,questions,initial):
    result={}
    for q,i in index.items():
        a,b=([v for v in vectors if v[i]==x] for x in "10")
        def newly(sub):
            if not sub:return None
            return sum(len({v[j] for v in vectors})==2 and len({v[j] for v in sub})==1
                       for key,j in index.items() if key!=q)
        result[q]=dict(include=len(a),exclude=len(b),power=len(a)*len(b),cost=1,
                       size=len(questions[q]),initial=initial[q],
                       new_include=newly(a),new_exclude=newly(b),
                       kind="split" if a and b else "challenge" if initial[q] else "shared")
    return result


def step(d):
    fields(d,"pool questions policy budget answers withdraw parent")
    pool=d["pool"]
    c=pool["config"]
    purpose=pool["purpose"]
    policy,budget=d["policy"],d["budget"]
    check(policy in c["policies"] and type(budget)==int and budget in c["budgets"],"trial")
    questions={}
    for q in d["questions"]:
        fields(q,"id methods")
        check(text(q["id"]) and q["id"] not in questions,"question id")
        questions[q["id"]]=q["methods"]
    index={q:states(c).index(feature(c,ms)) for q,ms in questions.items()}
    check(len(set(index.values()))==len(index),"question collision")
    base={r["id"] for r in pool["evidence"]}
    revoked=set(d["withdraw"])
    check(len(revoked)==len(d["withdraw"]) and revoked<=base|{x["ref"] for x in d["answers"]},"withdrawal")
    if revoked&base:
        pool=rebuild(dict(config=c,purpose=purpose,scope=pool["identity"]["scope"],
                          facts=[r for r in pool["evidence"] if r["id"] not in revoked]))
    check(pool["status"] in ("investigating","candidate_only"),"incomplete pool")
    live={k:g["bits"] for k,g in pool["groups"].items()}
    initial={}
    for q,i in index.items():
        positives=sum(v[i]=="1" for v in live.values())
        initial[q]=positives*(len(live)-positives)
    branch=[purpose,policy,budget]
    active=[r["id"] for r in pool["evidence"]]
    dropped={}
    seen=set(base)
    used=set()
    stop=None
    cost=len(d["answers"])
    check(cost<=budget,"over budget")
    for a in d["answers"]:
        fields(a,"purpose qid answer ref")
        q,ref,value=a["qid"],a["ref"],a["answer"]
        if a["purpose"]!=purpose or not text(ref) or not text(q) or q not in index or q in used:
            stop="invalid"
            break
        if ref in seen:
            stop="id_reuse"
            break
        seen.add(ref)
        used.add(q)
        if ref in revoked:continue
        if value not in ("include","exclude"):
            stop={"unknown":"unconfirmed","conditional":"conditional","error":"unavailable",
                  "conflict":"evidence_conflict"}.get(value,"invalid") if text(value) else "invalid"
            break
        confirm=digest([branch,a])
        active.append(confirm)
        for k in list(live):
            if (live[k][index[q]]=="1")!=(value=="include"):
                dropped[k]=confirm
                del live[k]
    pending={q:i for q,i in index.items() if q not in used}
    table=table_for(list(live.values()),pending,questions,initial)
    selected=None
    if not stop:
        if not live:stop="hypothesis_gap"
        elif not pending:stop="exhausted"
        elif cost==budget:stop="budget"
        else:
            selected=select(policy,table,initial,cost,budget-cost,len(live))
            if selected is None:stop="no_split"
    prompt=None
    if selected:
        scope=pool["identity"]["scope"]
        prompt=(f'{purpose}・規定{scope["rule_id"]} {scope["revision"]}・{scope["subject"]}で、'
                f'適用した補正が {sorted(questions[selected])} だけの場合に、この欄へ記載できますか。'
                '可・不可・未確認・条件付きのいずれかと根拠を示してください。')
    head=digest([pool["evidence"],d["answers"],d["withdraw"]])
    ids=sorted(live)
    return dict(parent=d["parent"],head=head,branch=branch,snapshot_id=digest([branch,d["parent"],head,ids]),
                active=active,ids=ids,rejected=dropped,cost=cost,facts=len(active),table=table,
                selected=selected,prompt=prompt,stop=stop,
                tie_break="reserve: size,id / split: -power,id / challenge: -initial,size,id")


def predict(d):
    return step(d)
