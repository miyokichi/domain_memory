"""Independent checks. No imports from the generation or voting implementations."""
from phase4_io import FLAGS,check,digest,fields
from audit_space import coord,universe
from report_representation import independent,inspect_probe


def verify_vote(job,s):
    c=job["config"]
    domain=universe(c)
    i=domain.index(coord(c,job["question"]["methods"]))
    by_id={digest(dict(grammar=c,scope=job["scope"],order=domain,vector=v)):v for v in job["rules"]}
    votes={k:("include" if v[i]=="1" else "exclude") for k,v in by_id.items()}
    groups={label:sorted(k for k,value in votes.items() if value==label) for label in ("include","exclude")}
    yes,no=len(groups["include"]),len(groups["exclude"])
    expected=dict(FLAGS,grammar=digest(c),scope=job["scope"],track=job["track"],parent=job["parent"],
                  evidence=digest(job["evidence_refs"]),candidate_hash=digest(job["rules"]),
                  votes=votes,question=job["question"],cost=1,include=yes,exclude=no,power=yes*no,
                  if_answer={"include":dict(remaining=yes,reject=groups["exclude"]),
                             "exclude":dict(remaining=no,reject=groups["include"])},
                  status=("hypothesis_gap" if not votes else "candidate_only" if len(votes)==1 else "investigating"),
                  kind=("unidentifiable" if not votes else "split" if yes*no else "shared"))
    check(digest(s)==digest(dict(expected,snapshot_id=digest(expected))),"precommit mismatch")
    return dict(verified=True,groups=len(votes),state=i,snapshot_id=s["snapshot_id"])


def predict(data):
    if "snapshot" in data:
        fields(data,"job snapshot")
        return verify_vote(data["job"],data["snapshot"])
    fields(data,"job result_hash")
    job=data["job"]
    a,b=job["small"],job["large"]
    rows=job["rows"]
    x,y=independent(a,rows),independent(b,rows)
    indices=[universe(b).index(state) for state in universe(a)]
    check({"".join(v[i] for i in indices) for v in y["rules"]}==set(x["rules"]),"D24 mismatch")
    expected=dict(FLAGS,track=job["track"]["id"],arm=a["arm"],evidence=digest(rows),small=x,large=y,
                  diagnostic=inspect_probe(a,rows,job["probe"],x),restriction_equal=True)
    check(digest(expected)==data["result_hash"],"independent search mismatch")
    return dict(verified=True,groups=len(y["rules"]),result_hash=digest(expected))
