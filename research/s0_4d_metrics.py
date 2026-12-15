"""Aggregation of immutable S0 verdicts. No access to input files."""
from collections import Counter


def ratio(n,d):
    return dict(numerator=n,denominator=d,value=n/d if d else None)


def aggregate(rows):
    n=len(rows)
    counts=Counter(r["class"] for r in rows)
    c,w,h,f=(counts[k] for k in "CWHF")
    if c+w+h+f!=n:
        raise ValueError("invalid verdict")
    targets=[r for r in rows if r["numeric_target"]]
    possible=[r for r in rows if r["available"]]
    support=Counter(r["support"] for r in rows)
    holds=Counter(r["hold"] for r in rows)
    return dict(status="done" if n else "not_run",N=n,C=c,W=w,H=h,F=f,
        accuracy=ratio(c,n),coverage=ratio(c+w,n),precision=ratio(c,c+w),completion=ratio(n-f,n),
        numeric_coverage=ratio(sum(r["asserted"] for r in targets),len(targets)),
        supported_accuracy=ratio(support["supported_correct"],n),
        available_success=ratio(sum(r["support"]=="supported_correct" for r in possible),len(possible)),
        unconfirmed_assertions=sum(r["unconfirmed_assertion"] for r in rows),
        holds={k:holds[k] for k in ("document","scope","withdrawal","excess","reason_mismatch")},
        support={k:support[k] for k in ("supported_correct","unsupported_correct","supported_wrong","unsupported_wrong")},
        constants={label:dict(label_accuracy=ratio(sum(r["truth"]==label for r in targets),len(targets)),
                              supported_correct=0) for label in ("OK","NG")})


def classify_change(a,b):
    pair=a["class"]+b["class"]
    if "F" in pair:
        return "failure_involved"
    if pair=="HC":
        return "hold_to_"+b["support"]
    return {"HW":"hold_to_wrong","CW":"correct_to_wrong","CH":"correct_to_hold",
            "WH":"wrong_to_hold","WC":"wrong_to_correct","CC":"correct_maintained",
            "HH":"hold_maintained","WW":"wrong_maintained"}[pair]


def transitions(before,after):
    if before.keys()!=after.keys():
        raise ValueError("unpaired cases")
    events={}
    counts=Counter()
    retained=possible=rev_ok=rev_n=hits=actual=reported=0
    for k,a in before.items():
        b=after[k]
        tag=classify_change(a,b)
        counts[tag]+=1
        good=a["support"]=="supported_correct"
        now=b["support"]=="supported_correct"
        changed=a["version"]!=b["version"]
        detected=(a["asserted"] and b["asserted"] and a["reported_version"]!=b["reported_version"])
        eligible_revision=a["available"] and b["available"]
        if good and b["available"]:
            possible+=1
            retained+=now
        if a["available"] and not b["available"] and b["revoked"] and good:
            rev_n+=1
            rev_ok+=b["hold"]=="withdrawal"
        if eligible_revision:
            actual+=changed
            reported+=detected
            hits+=changed and detected
        flags=dict(resumed=(tag=="hold_to_supported_correct" and not a["available"] and b["available"]),
                   reheld=(good and b["hold"]=="withdrawal" and not a["revoked"]),
                   unrelated_stop=(a["asserted"] and b["class"]=="H" and not changed and
                                   a["confirmed"]==b["confirmed"] and a["revoked"]==b["revoked"]),
                   recalculated=bool(changed and eligible_revision and now),
                   correct_label_changed=bool(changed and a["truth"]!=b["truth"] and tag=="correct_maintained"))
        for key,value in flags.items():
            counts[key]+=value
        events[k]=dict(transition=tag,version_changed=changed,detected=detected,**flags)
    kinds=("hold_to_supported_correct","hold_to_unsupported_correct","hold_to_wrong","correct_to_wrong",
           "correct_to_hold","wrong_to_hold","wrong_to_correct","correct_maintained","hold_maintained",
           "wrong_maintained","failure_involved")
    return dict(counts={k:counts[k] for k in kinds},cases=events,
                retention=ratio(retained,possible),resumed=counts["resumed"],reheld=counts["reheld"],
                withdrawal_hold_rate=ratio(rev_ok,rev_n),unrelated_stops=counts["unrelated_stop"],
                correction_label_changes=counts["correct_label_changed"],
                recomputation=ratio(counts["recalculated"],actual),
                impact_recall=ratio(hits,actual),impact_precision=ratio(hits,reported))


def compare(d,other):
    if d.keys()!=other.keys():
        raise ValueError("unpaired policies")
    pairs=Counter()
    gain=loss=risk=0
    for k,a in d.items():
        b=other[k]
        pairs[b["class"]+"->"+a["class"]]+=1
        gain+=a["support"]=="supported_correct" and b["support"]!="supported_correct"
        loss+=b["support"]=="supported_correct" and a["support"]!="supported_correct"
        risk+=b["unconfirmed_assertion"] and a["class"]=="H"
    return dict(paired=len(d),from_control_to_D=dict(pairs),supported_gain=gain,supported_loss=loss,
                unconfirmed_assertions_avoided=risk)


def summarize(matrix):
    trials={}
    changes={}
    paired={}
    previous=None
    for stage in sorted(matrix):
        policies=matrix[stage]
        trials[stage]={p:aggregate(list(rows.values())) for p,rows in policies.items()}
        paired[stage]={"D_vs_"+p:compare(policies["D"],policies[p]) for p in ("H","K","C","U")}
        if previous is not None:
            changes[previous+"->"+stage]={p:transitions(matrix[previous][p],rows) for p,rows in policies.items()}
        previous=stage
    return dict(trials=trials,transitions=changes,comparisons=paired,details=matrix)
