"""Outer controls only. No discovery of input files and no scoring imports."""
import base64
from hashlib import sha256
import os
from pathlib import Path
import tempfile
from phase4_io import ROOT, FLAGS, canonical, check, digest, hashed, isolated, verify, text
from case_worker_4d import validate
from case_decision_4d import empty
from case_scope_4d import POLICIES
from case_history_4d import current

WORKER = ["case_worker_4d.py","case_history_4d.py","case_scope_4d.py","case_decision_4d.py",
          "case_sources_4d.py","resume_case.py","evidence_paths.py","source_reader.py",
          "semantic_proposal.py","semantic_transfer.py","context_diff.py"]


def atomic(root,name,obj):
    """Publish a completed file only if absent, including under competing creators."""
    check(root.resolve()==root.absolute() and Path(name).name==name,"output path")
    target = root/name
    raw = obj if isinstance(obj,bytes) else canonical(obj)+b"\n"
    with tempfile.TemporaryDirectory(dir=root) as t:
        path = Path(t)/"data"
        with path.open("xb") as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        if os.name=="nt":
            path.rename(target)  # Windows refuses an existing target.
        else:
            os.link(path,target)
    h = hashed(target)
    check(h==sha256(raw).hexdigest(),"write drift")
    return h


def verify_record(root,name,pin,parent):
    check(hashed(root/name)==pin,"seal mismatch")
    obj = verify(root,name)
    check(obj["parent"]==parent,"wrong parent")
    return obj


def launch(module,files,job):
    code = {k:hashed(ROOT/k) for k in ["phase4_io.py",*files]}
    r = isolated(module,files,job)
    code["input.json"] = sha256(canonical(job)+b"\n").hexdigest()
    check(set(r["reads"])==set(code) and all(hashed(ROOT/k)==code[k] for k in files+["phase4_io.py"]),
          "unexpected dependencies")
    return r["output"],dict(FLAGS,hashes=code,reads=r["reads"],result=digest(r["output"]),
                            exited=True,external_requests=0)


def run(job):
    try:
        validate(job)
    except (KeyError,ValueError,TypeError,AttributeError) as exc:
        raise ValueError("rejected before staging") from exc
    return launch("case_worker_4d",WORKER,job)


def snapshot_job(state,head):
    return dict(action="restore",state=state,head=head)


def job_for(state,head,policy,meta,data,pin):
    current(state,head)
    check(type(data) is bytes and sha256(data).hexdigest()==pin,"wrong input digest")
    request = {k:meta[k] for k in ("case_id","source_id","lot_id")}
    request.update(source_sha256=pin,knowledge_as_of=state["stage"])
    return dict(action="predict",state=state,head=head,policy=policy,request=request,
                workbook=base64.b64encode(data).decode("ascii"))


def commit(state,head,payload,read_head):
    current(state,head)
    check(read_head()==head,"evidence changed before commit")
    return payload


def evaluate(job,read_head):
    check(job["action"]=="predict","prediction only")
    current(job["state"],read_head())
    result,audit = run(job)
    check(result["snapshot_id"]==job["head"] and result["case_id"]==job["request"]["case_id"]
          and result["policy"]==job["policy"],"prediction binding")
    return commit(job["state"],job["head"],dict(prediction=result,audit=audit),read_head)


def batch(state,head,meta,data,pin,read_head):
    current(state,read_head())
    if data is None:
        check(text(meta["case_id"]),"missing case identity")
        rows = {}
        for p in POLICIES:
            row = dict(empty(meta["case_id"],state,p),execution_status="error",entry="error",
                       trace={"error":"source_unavailable"})
            rows[p] = dict(prediction=row,audit=dict(FLAGS,reads=[],result=digest(row),worker_started=False))
        return commit(state,head,rows,read_head)
    rows = {p:evaluate(job_for(state,head,p,meta,data,pin),read_head) for p in POLICIES}
    return commit(state,head,rows,read_head)


def transition(state,head,plan,event,event_pin,read_head):
    """Called only after release. plan is read from the verified previous artifact."""
    current(state,head)
    current(state,read_head())
    check(digest(event)==event_pin,"event identity")
    job = dict(action="advance",state=state,head=head,event=event,commit=digest(plan) if plan else None)
    after,audit = run(job)
    replay,proof = run(snapshot_job(after["state"],digest(after["state"])))
    check(replay==after,"separate process divergence")
    return commit(state,head,dict(FLAGS,parent=head,event=event_pin,after=after,
                                  audit=audit,replay=proof),read_head)
