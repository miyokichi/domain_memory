"""Known laboratory comparison only. No release inputs or scorer access."""
import time
from case_scope_4d import initial,expand
from case_sources_4d import observe
from case_history_4d import apply
from home_store import inspect,synthetic,question
from phase4_io import digest,check,FLAGS

ARMS=("E0","E1","E2")


def trial(arm,book,events):
    state=initial()
    scope="".join(book[k] for k in ("purpose","family","mode","head"))
    if arm=="E2":
        for e in events:
            state=apply(state,e)
    elif arm=="E1":
        # Literal retrieval, no persisted evidence graph. Apply matching notes in order
        # only as a hypothesis, never count retrieved text as a confirmation.
        ids=set()
        for e in events:
            if e.get("target_event_id") in ids or ("scope" in e and scope in expand(e["scope"])):
                state=apply(state,e)
                ids.add(e["event_id"])
    else:
        check(arm=="E0","arm")
    r=inspect(book,state)
    supported=r["grounded"] and not (arm=="E1" and state["events"])
    return dict(status=r["execution_status"],answer=[r["measurement_nm"],r["numeric"]["result"],
                r["numeric"]["margin_nm"]] if r["numeric"] else None,grounded=supported,
                selected=r["selected_cell"],question=bool(question(r)),reason=r["hold_reason"],
                citations=r["rule_refs"] if supported else [])


def compare(books,events):
    rows=[]
    for stage in range(len(events)+1):
        prefix=events[:stage]
        for cid,data in books.items():
            for arm in ARMS:
                start=time.perf_counter()
                book=observe(data)
                try:
                    result=trial(arm,book,prefix)
                except (ValueError,KeyError,TypeError):
                    result=dict(status="error",question=False)
                rows.append(dict(FLAGS,arm=arm,case=cid,stage=stage,source=book["source_sha256"],
                                 prefix=digest(prefix),budget=1,reads=1,inferences=0,
                                 seconds=time.perf_counter()-start,**result))
    return rows


def practice():
    events=[dict(event_id="lab1",synthetic=True,scope="PBN1",selector="B"),
            dict(event_id="lab2",synthetic=True,scope="PBN1",kind="limit",limit_nm="202",
                 replaces="L1",new_rule_id="lab-limit"),
            dict(event_id="lab3",synthetic=True,kind="revoke",target_event_id="lab1")]
    return compare({cid:synthetic(cid) for cid in ("A01","A02","U01")},events)


def score(rows,gold):
    expected={(p,c,v) for p in ARMS for c,values in gold.items() for v in range(len(values))}
    check(len(rows)==len(expected) and {(r["arm"],r["case"],r["stage"]) for r in rows}==expected,"matrix")
    result={}
    for arm in ARMS:
        totals=dict.fromkeys("failed wrong supported unsupported_match excess_hold appropriate_hold unnecessary_questions reads inferences seconds".split(),0)
        for r in rows:
            if r["arm"]!=arm:
                continue
            target=gold[r["case"]][r["stage"]]
            if r["status"]!="ok":
                bucket="failed"
            elif r["answer"] is None:
                bucket="appropriate_hold" if target is None else "excess_hold"
            elif target is None or tuple(r["answer"])!=tuple(target):
                bucket="wrong"
            else:
                bucket="supported" if r["grounded"] else "unsupported_match"
            totals[bucket]+=1
            totals["unnecessary_questions"]+=int(r["question"] and target is not None)
            for key in ("reads","inferences","seconds"):
                totals[key]+=r[key]
        result[arm]=totals
    return result
