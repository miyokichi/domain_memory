"""Offline verification of the committed Phase 3F session sequence, before scoring."""
from collections import Counter
from hashlib import sha256
import json
from statistics import median
import subprocess
import sys

from live3f_run import (ARMS, OUT, arm_file, audit, checksum, frozen_pack, locked,
                        plan, read, records, require, reservation, save, tasks)
from demo_discovery import KIT
from report_discovery import compare


def verify():
    manifest = read(OUT/"manifest.json")
    n = manifest["inferences"]
    require(1<=n<=33 and manifest["mode"]=="live" and manifest["model_checks"]==1,"unexpected budget")
    names = {"models.json","plan.json","frozen.json","freeze.json","brief.json","full.json"}
    names |= {f"{prefix}-{i:02}.json" for prefix in ("attempt","response") for i in range(1,n+1)}
    require(names==manifest["files"].keys(),"incomplete experiment")
    d = {name:locked(OUT/name,h) for name,h in manifest["files"].items()}
    require(d["plan.json"]==plan(),"protocol mismatch")
    first = d["response-01.json"]
    frozen = d["frozen.json"]
    h = manifest["files"]["frozen.json"]
    require(frozen==frozen_pack(d["plan.json"]["version"],first) and
            d["freeze.json"]==dict(frozen_sha256=h,discovery_sha256=manifest["files"]["response-01.json"]),
            "changed definitions")
    require(manifest["state"]==first["result"]["state"],"changed discovery state")
    sequence = [dict(stage="discovery",records=records("discovery"))]
    sequence.extend(tasks(frozen["definitions"],records("transfer")))
    require(len(sequence)==n,"wrong attempt count")
    events,summary = [],[]
    for i,task in enumerate(sequence,1):
        entry = d[f"response-{i:02}.json"]
        pre = reservation(task,i)
        require(d[f"attempt-{i:02}.json"]==pre,"unexpected preview")
        audit(task,entry,pre)
        e = entry["response"]
        require("error" not in e and e["http"]==200 and e["model"]==d["plan.json"]["model"],"transport error")
        summary.append(dict(**pre,pid=entry["pid"],seconds=e["seconds"],tokens=e["tokens"],
                            response_sha256=e["response_sha256"],finish=e["finish"],
                            state=entry["result"]["state"],reason=entry["result"].get("error")))
        if i>1:
            events.append(dict(entry,arm=task["stage"]))
    metrics = {}
    for stage in ("discovery",*ARMS):
        subset = [e for e in summary if e["arm"]==stage]
        if stage in ARMS:
            require(d[stage+".json"]==arm_file(stage,h,events),"prediction mismatch")
        metrics[stage]=dict(requests=len(subset),seconds=round(sum(e["seconds"] for e in subset),5),
                            median_seconds=median(e["seconds"] for e in subset) if subset else None,
                            invalid=sum(e["state"]=="invalid" for e in subset))
    return dict(manifest_sha256=checksum(OUT/"manifest.json"),inferences=n,
                distinct_pids=len({e["pid"] for e in summary}),verified_requests=len(summary),
                verified_responses=len(summary),timing=metrics,elapsed_seconds=manifest["elapsed"],
                transport_seconds=round(sum(e["seconds"] for e in summary),5),events=summary)


def grade():
    review = verify()
    first = read(OUT/"response-01.json")["result"]
    report = dict(mode="live",manifest_sha256=review["manifest_sha256"],state=first["state"],
                  rejected=first["rejected"],scorer_sha256=checksum(KIT/"score.py"),
                  definition_semantics_review=None)
    if first["state"] in ("invalid","transport_error"):
        return review,dict(report,scores=None)
    scores = {}
    for arm in ARMS:
        p = OUT/f"{arm}.json"
        cmd = [sys.executable,"-I","-B","-S","-X","utf8",str(KIT/"score.py"),str(OUT/"frozen.json"),str(p)]
        proc = subprocess.run(cmd,capture_output=True,encoding="utf8")
        require(proc.returncode==0,proc.stderr)
        s = json.loads(proc.stdout)
        require(s["arm"]==arm,"wrong arm")
        rows = read(p)["rows"]
        s["predictions"] = dict(Counter(r["status"] for r in rows))
        s["novel_values"] = [r for r in rows if r["status"]=="novel"]
        s["unmatched"] = [d for d in first["definitions"] if d["temporary_id"] in s["unaligned_or_duplicate_ids"]]
        scores[arm] = s
    a,b = scores["brief"],scores["full"]
    require(a["alignment"]==b["alignment"],"inconsistent anchors")
    pairs = compare(a,b,[r["obs"] for r in records("transfer")],a["anchored"][1])
    require(verify()==review,"experiment changed")
    return review,dict(report,scores=scores,pairs=pairs,changes=dict(Counter(p["change"] for p in pairs)))


if __name__=="__main__":
    audit_result,results = grade()
    for name,obj in (("audit.json",audit_result),("scores.json",results)):
        if sys.argv[1:]==["--verify"]:
            require(read(OUT/name)==obj,"result changed: "+name)
        else:
            require(not sys.argv[1:],"unsupported argument")
            save(OUT/name,obj)
    print(audit_result["inferences"],audit_result["timing"],results.get("changes"))
