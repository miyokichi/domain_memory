"""R2 isolated operations. Update one series or vote from its sealed live pool."""
from phase4_io import FLAGS,check,digest,fields,text
from representation_space import status
from representation_trial import group_id,filter_groups,precommit


def predict(job):
    base="config scope track evidence_refs rules question parent"
    c,scope,track,refs,rules,q,parent=(job[k] for k in base.split())
    fields(q,"id methods complete question")
    check(q["complete"] is True and text(q["id"]),"incomplete question")
    if "record" not in job:
        fields(job,base)
        fields(parent,"snapshot_id pool_seal")
        return precommit(c,scope,track,refs,rules,q,parent)
    fields(job,base+" source record")
    fields(parent,"snapshot_id seal")
    r=job["record"]
    fields(r,"id purpose scope answer")
    check(r["purpose"]==scope["purpose"] and r["scope"]=="common/"+scope["purpose"]
          and text(r["id"]) and text(job["source"]) and r["answer"] in ("include","exclude"),
          "invalid confirmation")
    fact=dict(id=r["id"],answer=r["answer"],methods=q["methods"],ref=job["source"])
    remaining=filter_groups(c,rules,[fact])
    ids={v:group_id(c,scope,v) for v in rules}
    live=sorted(ids[v] for v in remaining)
    rejected=sorted(ids[v] for v in rules if v not in remaining)
    evidence=dict(question=q["id"],record=r,source=job["source"],methods=q["methods"])
    check(digest(evidence) not in refs,"reused confirmation")
    body=dict(FLAGS,config=c,track=track,scope=scope,parent=parent,mode="exogenous_prefix",
              autonomous=False,cost_spent=1,confirmation=evidence,evidence_refs=refs+[digest(evidence)],
              rules=remaining,live=live,rejected=rejected,status=status(len(live)))
    return dict(body,snapshot_id=digest(body))
