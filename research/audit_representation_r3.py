"""Independent D32 enumeration using only this branch's active initial rows."""
from phase4_io import fields,check,digest
from report_representation import independent


def predict(job):
    fields(job,"config facts expected_hash")
    result=independent(job["config"],job["facts"])
    check(digest(result)==job["expected_hash"],"independent enumeration")
    return dict(passed=True,groups=len(result["rules"]),verified_hash=digest(result))
