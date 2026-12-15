"""R1 pre-disclosure worker. Receives no confirmations, event or other tracks."""
from phase4_io import fields,check,digest
from representation_trial import precommit


def predict(job):
    fields(job,"config scope track evidence_refs rules question parent")
    parent=job["parent"]
    fields(parent,"snapshot_id pool_seal")
    body={k:job[k] for k in ("config","scope","track","evidence_refs","rules")}
    check(parent["snapshot_id"]==digest(body) and len(parent["pool_seal"])==64,"pool mismatch")
    return precommit(job["config"],job["scope"],job["track"],job["evidence_refs"],
                     job["rules"],job["question"],parent)
