"""Compare closed lab variants. Labels enter only after prediction."""
import time
from home_record import OUT,verify
from home_skills import isolated,revoke
from phase4_io import digest,read,check

PARENT="0ffd4385bc90e63a503eb43bdafcf1aad1d2678c2bb2fcbd46bb143c1c59b24e"


def predict(groups):
    folder=OUT/"6B"/"run01"
    check(verify(folder)==PARENT,"6B changed")
    controls=read(folder/"audit.json")["details"]
    proposal=controls["candidate"]
    versions=dict(old=revoke(proposal),manual=controls["manual"],auto=proposal["after"])
    runs=[]
    for group in groups:
        matrix={}
        for arm,config in versions.items():
            start=time.perf_counter()
            results=[isolated(config,ex) for ex in group]
            matrix[arm]=dict(seconds=time.perf_counter()-start,outputs=results,version=digest(config))
        runs.append(matrix)
    return dict(groups=runs,seal=digest(runs))


def disposition(gain,regressions,new_wrong):
    if regressions or new_wrong or gain<0:
        return "reject"
    return "hold"


def assess(predictions,gold):
    groups=predictions["groups"]
    check(digest(groups)==predictions["seal"] and len(groups)==len(gold)==2,"prediction changed")
    report=dict(predictions=predictions,external_score=None,live_model=None)
    for name,group,targets in zip(["known","lab"],groups,gold):
        report[name]={}
        baseline=group["old"]["outputs"]
        def good(o,t):
            return (o["answer"],o["quote"],o["questions"])==tuple(t)
        def wrong(o,t):
            return o["answer"] is not None and (o["answer"],o["quote"])!=tuple(t[:2])
        for arm,r in group.items():
            outputs=r["outputs"]
            check(len(outputs)==len(targets)==len(baseline)>0 and
                  [o["input_sha256"] for o in outputs]==[o["input_sha256"] for o in baseline],"input mismatch")
            hits=sum(good(x,t) for x,t in zip(outputs,targets))
            supported=sum(t[1] is not None for t in targets)
            quotes=sum(t[1] is not None and x["quote"]==t[1] for x,t in zip(outputs,targets))
            report[name][arm]=dict(N=len(outputs),correct=hits,success_rate=hits/len(outputs),
                wrong_assertions=sum(wrong(x,t) for x,t in zip(outputs,targets)),
                quote_rate=quotes/supported if supported else None,
                unnecessary_questions=sum(max(0,x["questions"]-t[2]) for x,t in zip(outputs,targets)),
                unnecessary_reads=sum(x["calls"]-1 for x in outputs),calls=sum(x["calls"] for x in outputs),
                seconds=r["seconds"],inferences=0,
                regressions=sum(good(b,t) and not good(x,t) for b,x,t in zip(baseline,outputs,targets)),
                new_wrong=sum(not wrong(b,t) and wrong(x,t) for b,x,t in zip(baseline,outputs,targets)))
    auto=report["lab"]["auto"]
    report["status"]=disposition(auto["correct"]-report["lab"]["old"]["correct"],
                                 auto["regressions"]+report["known"]["auto"]["regressions"],
                                 auto["new_wrong"]+report["known"]["auto"]["new_wrong"])
    report["reason"]="independent evidence required" if report["status"]=="hold" else "regression or harm"
    return report
