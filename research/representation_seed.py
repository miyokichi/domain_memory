"""Isolated initial synthesis for the taught track using the I1 grammar."""
from phase4_io import FLAGS,fields,check,digest
from representation_space import synthesize,restrict,evaluate,diagnostic


def predict(job):
    fields(job,"small large scope track rows probe")
    track=job["track"]
    rows=job["rows"]
    check(track["teach"] is True and track["purpose"]==job["scope"]["purpose"] and
          len(rows)==17 and rows[-1]["methods"]==job["probe"]["methods"],"taught track only")
    a,b=job["small"],job["large"]
    check(a["domain"]=="D24" and b["domain"]=="D32" and
          all(a[k]==b[k] for k in a if k not in ("domain","other_counts")),"inconsistent grammar")
    small,large=synthesize(a,rows),synthesize(b,rows)
    for c,pool in ((a,small),(b,large)):
        check("rules" in pool,pool["status"])
        check(all(evaluate(c,r)==v for v,r in pool["rules"].items()),"vector mismatch")
    check(restrict(b,a,large["rules"])==set(small["rules"]),"D32 restriction")
    return dict(FLAGS,track=track["id"],arm=a["arm"],evidence=digest(rows),
                diagnostic=diagnostic(a,rows,job["probe"],small),small=small,large=large,restriction_equal=True)
