"""Single-purpose operations. No response table, archived runs or scorer imports."""
from phase4_io import FLAGS,check,digest,fields,text
from rule_space import states,feature
from question_plan import outcome
from representation_space import diagnostic,restrict,status,synthesize,evaluate


def forecast(vectors,index):
    return outcome(vectors,index)


def current(snapshot,head):
    body={k:v for k,v in snapshot.items() if k!="snapshot_id"}
    check(head==snapshot["snapshot_id"]==digest(body),"stale snapshot")
    return head


def group_id(c,scope,vector):
    return digest(dict(grammar=c,scope=scope,order=states(c),vector=vector))


def precommit(c,scope,track,rows,rules,question,parent):
    fields(question,"id methods complete question")
    check(question["complete"] is True and text(question["id"]) and text(question["question"]),"probe")
    i=states(c).index(feature(c,question["methods"]))
    votes={group_id(c,scope,v):("include" if v[i]=="1" else "exclude") for v in rules}
    yes=sum(x=="include" for x in votes.values())
    no=len(votes)-yes
    options={answer:dict(remaining=count,reject=sorted(k for k,v in votes.items() if v!=answer))
             for answer,count in (("include",yes),("exclude",no))}
    body=dict(FLAGS,grammar=digest(c),scope=scope,track=track,parent=parent,evidence=digest(rows),
              candidate_hash=digest(rules),votes=votes,question=question,cost=1,include=yes,exclude=no,
              power=yes*no,if_answer=options,status=status(len(votes)),
              kind="unidentifiable" if not votes else "split" if yes and no else "shared")
    return dict(body,snapshot_id=digest(body))


def filter_groups(c,rules,confirmations):
    """Use only a disclosed prefix. Rebuild from the initial pool on withdrawal."""
    domain=states(c)
    live=dict(rules)
    for r in confirmations:
        fields(r,"id methods answer ref")
        check(r["answer"] in ("include","exclude") and text(r["ref"]),"unconfirmed")
        i=domain.index(feature(c,r["methods"]))
        live={v:t for v,t in live.items() if (v[i]=="1")==(r["answer"]=="include")}
    return live


def predict(job):
    """I1 accepts the public baseline only. Never substitutes an empty teaching event."""
    fields(job,"small large scope track rows probe")
    small,large,scope,track,rows,probe=(job[k] for k in ("small","large","scope","track","rows","probe"))
    check(track["purpose"]==scope["purpose"] and track["teach"] is False and len(rows)==16,"baseline only")
    check(small["domain"]=="D24" and large["domain"]=="D32","domain order")
    check(all(small[k]==large[k] for k in small if k not in ("domain","other_counts")),"grammar")
    a=synthesize(small,rows)
    check("rules" in a,a["status"])
    b=synthesize(large,rows)
    check("rules" in b,b["status"])
    check(restrict(large,small,b["rules"])==set(a["rules"]),"D32 restriction")
    for c,pool in ((small,a),(large,b)):
        check(all(evaluate(c,rule)==v for v,rule in pool["rules"].items()),"representative")
    dx=diagnostic(small,rows,probe,a)
    return dict(FLAGS,track=track["id"],arm=small["arm"],evidence=digest(rows),diagnostic=dx,
                small=a,large=b,restriction_equal=True)
