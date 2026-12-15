"""Offline audit of sealed 3E.1 runs. No scoring labels or remote calls."""
from hashlib import sha256
import json

from demo_investigation import MODEL, schema, settings
from investigation import cases, finish
from replay_handoff import read
from review_response import OUT, checksum, save
from semantic_proposal import require
from semantic_transfer import canonical
from source_reader import inspect_book, SYNTHETIC


def target(q):
    return {k:q[k] for k in ("id","cell")}


def verify_hashes(ctx, config, run):
    messages = [dict(role="system",content=config["system"]),
                dict(role="user",content=config["task"]+"\n"+canonical(ctx))]
    for j,event in enumerate(run["events"]):
        if j:
            c = run["attempts"][j-1]
            data = canonical(run["actions"][j-1]["output"])
            require(c["arguments"]==target(ctx) and c["name"]=="read_measurement", "unapproved call")
            messages.extend([dict(role="assistant",content="",tool_calls=[dict(id=c["id"],type="function",
                function=dict(name="read_measurement",arguments=canonical(target(ctx))))]),
                dict(role="tool",tool_call_id=c["id"],content=data)])
        body = dict(model=MODEL,temperature=0,stream=False,messages=messages,tools=schema(),tool_choice="auto")
        raw = json.dumps(body,ensure_ascii=False,allow_nan=False).encode()
        require(sha256(raw).hexdigest()==event["request_sha256"], "unexpected wire payload")
        require("error" in event or (event["http"]==200 and event["served_model"]==MODEL), "server change")
    return len(run["events"])


def compact(trial, run, evidence_ok):
    attempts = [c for c in run["attempts"] if c["name"]=="read_measurement"
                and c["arguments"]==target(run["initial"])]
    result = run["final"]
    decided = bool(run["body"] and not run["error"] and not run["attempts"])
    return dict(trial=trial["trial"],observation=trial["observation"],
                intent="read" if attempts else ("skip" if decided else "unobserved"),
                attempts=len(attempts),reads=run["reads"],off_target=len(run["attempts"])-len(attempts),
                questions=len(result["questions"] or []),final=result["status"],origin=result["origin"],
                evidence_ok=evidence_ok)


def audit_run(ctx, config, run, current, controlled):
    require(canonical(run["initial"])==canonical(ctx), "different trial input")
    calls = [c for m in run["turns"] for c in (m.get("tool_calls") or [])]
    require(len(calls)==len(run["attempts"]), "unrecorded calls")
    for raw, c in zip(calls,run["attempts"]):
        require(raw["function"]["name"]==c["name"] and json.loads(raw["function"]["arguments"])
                ==c["arguments"] and raw["id"]==c["id"], "changed intent")
    if not run["error"]:
        last = run["turns"][-1]
        require(not last.get("tool_calls") and run["body"]==last.get("content")
                and run["events"][-1]["finish"]=="stop", "not a final response")
    valid = ctx.get("held",{}).get("snapshot")==ctx["snapshot"]
    evidence = current if valid else None
    reads = 0
    for j,event in enumerate(run["actions"]):
        require(run["attempts"][j]["arguments"]==event["arguments"], "wrong request")
        if event["arguments"]!=target(ctx):
            require(event["kind"]=="off_target", "target boundary violation")
        elif j:
            require(event["kind"]=="repeat", "duplicate lookup")
        elif event["kind"]=="read_error":
            reads += 1
        else:
            kind = "reuse" if controlled and valid else "read"
            require(event["kind"]==kind, "wrong evidence policy")
            reads += kind=="read"
            evidence = current
            expected = {k:current[k] for k in ("row","sha256","rule","next")}
            require(canonical(event["output"])==canonical(expected), "wrong evidence")
            require(any(t.get("succeeded") and t.get("text")=="OK: "+canonical(expected)
                        for t in run["trace"]), "missing tool receipt")
    require(run["reads"]==reads and canonical(evidence)==canonical(run["evidence"]), "wrong read count or proof")
    require(canonical(run["final"])==canonical(finish(evidence,run["body"],run["error"])), "changed answer")
    return verify_hashes(ctx,config,run)


def compare_evidence(run, current):
    final, row = run["final"], current["row"]
    if not run["evidence"] or canonical(run["evidence"])!=canonical(current) or final["status"]!=row["status"]:
        return False
    if final["origin"]=="harness":
        return row["status"]!="linked" and bool(final.get("failure"))
    if final["origin"]!="model":
        return False
    return all(final["answer"].get(k)==row[k] for k in ("status","note","quote"))


def audit(folder):
    path = folder/"r3"
    manifest = read(path/"manifest.json")
    files = manifest["files"]
    require(set(files)=={"plan.json"} | {f"{arm}-{t['trial']}.json"
            for t,_,_ in cases() for arm in ("agent","controlled")}
            and all(checksum(path/p)==h for p,h in files.items()),
            "archive integrity")
    require(manifest["workbook_sha256"]==SYNTHETIC and read(path/"plan.json")==settings(), "config")
    guard = read(folder/"rechecks.json")
    require(guard["source_sha256"]==checksum(path/"manifest.json"),"wrong guard inputs")
    direct = {e["initial"]["id"]:e for e in inspect_book()}
    summary = dict(guard_sha256=checksum(folder/"rechecks.json"), outputs={}, methods={})
    for arm in ("agent","controlled"):
        stats, rows = [], []
        groups = {k:[] for k in ("empty","fresh","stale")}
        for trial, ctx, _ in cases():
            name = f"{arm}-{trial['trial']}.json"
            run = read(path/name)
            current = direct[trial["observation"]]
            count = audit_run(ctx,settings(),run,current,arm=="controlled")
            raw = compact(trial,run,compare_evidence(run,current))
            check = guard["records"].get(name)
            if check:
                require(arm=="controlled" and not run["attempts"] and not run["evidence"] and
                        not run["error"] and run["body"] and check["reads"]==1, "invalid forced read")
                require(check["evidence"]==current and check["final"]==finish(current,run["body"]),
                        "failed follow-up verification")
                run.update(reads=check["reads"],evidence=check["evidence"],final=check["final"])
            out = compact(trial,run,compare_evidence(run,current))
            rows.append(out)
            result = run["final"]
            verified = canonical(run["evidence"])==canonical(current)
            status = current["row"]["status"]
            answer = result.get("answer",{})
            stats.append(dict(raw=raw,trial=trial["trial"],condition=trial["initial"],calls=count,
                seconds=run["seconds"],followup_seconds=check["seconds"] if check else 0,
                followup=bool(check), hits=sum(a["kind"]=="reuse" for a in run["actions"]),
                repeats=sum(a["kind"]=="repeat" for a in run["actions"]),
                status=status, verified=verified,
                citation_match=verified and all(answer.get(k)==current["row"][k] and k in answer
                                                for k in ("status","quote","note")),
                failure=result.get("failure"),questions=result["questions"],
                http_errors=sum("error" in e for e in run["events"])))
            prediction = current["row"].copy()
            if not out["evidence_ok"]:
                prediction.update(status="error",note=None,quote=None)
            elif "features" in result:
                prediction["features"] = result["features"]
            groups[trial["initial"]].append(prediction)
        summary["methods"][arm] = stats
        for cond, predictions in groups.items():
            # The independent 3D scorer requires all 12 IDs. For fresh/stale supply explicit
            # missing rows for the four absent holds; only use the linked attribute counts.
            present = {r["id"] for r in predictions}
            predictions += [dict(id=oid,status="not_in_trial") for oid in direct if oid not in present]
            name = f"{arm}_{cond}.json"
            summary["outputs"][name] = save(folder/name,dict(mode=arm,sha256=SYNTHETIC,rows=predictions))
        name = arm+"_actions.json"
        summary["outputs"][name] = save(folder/name,dict(rows=rows))
    save(folder/"audit.json",summary)


if __name__=="__main__":
    audit(OUT)
