"""3F post-run scoring only. Start after demo_discovery.py has exited."""
import argparse
from collections import Counter
import json
import subprocess
import sys

from demo_discovery import ARMS, BASE, KIT, checksum, read, records, require, save, verify


def compare(brief,full,observations,axes):
    failures = [{(r["obs"],r["axis"]):r["reason"] for r in s["failures"]} for s in (brief,full)]
    pairs = []
    for obs in observations:
        for axis in range(axes):
            a,b = (f.get((obs,axis)) for f in failures)
            if a:
                change = "both_failed" if b else "improved"
            else:
                change = "regressed" if b else "both_correct"
            pairs.append(dict(obs=obs,axis=axis,brief_error=a,full_error=b,change=change))
    return pairs


def score(folder):
    manifest = verify(folder)
    pack = read(folder/"frozen.json")
    report = dict(live=None,mode="offline_mock",manifest_sha256=checksum(folder/"manifest.json"),
                  discovery_state=manifest["stage"],meaning_review=None,unknown_review=None,
                  mock_requests=manifest["mock_requests"],inferences=0,
                  rejected=read(folder/"discovery.json")["result"]["rejected"])
    if manifest["stage"] in ("transport_error","invalid"):
        return dict(report,mock_scores=None)
    results = {}
    for arm in ARMS:
        path = folder/(arm+".json")
        proc = subprocess.run([sys.executable,"-I","-B","-S","-X","utf8",str(KIT/"score.py"),
                               str(folder/"frozen.json"),str(path)],capture_output=True,encoding="utf8")
        require(proc.returncode==0,proc.stderr)
        s = json.loads(proc.stdout)
        require(s["arm"]==arm,"wrong score")
        rows = read(path)["rows"]
        s["predicted"] = {k:sum(r["status"]==k for r in rows)
                          for k in ("known","novel","unknown","error")}
        s["novel_values"] = [r for r in rows if r["status"]=="novel"]
        s["unmatched"] = [d for d in pack["definitions"]
                          if d["temporary_id"] in s["unaligned_or_duplicate_ids"]]
        results[arm] = s
    require(results["brief"]["alignment"]==results["full"]["alignment"],"alignment changed")
    pairs = compare(results["brief"],results["full"],[r["obs"] for r in records("transfer")],
                    results["brief"]["anchored"][1])
    require(verify(folder)==manifest and checksum(folder/"manifest.json")==report["manifest_sha256"],
            "experiment changed during scoring")
    return dict(report,mock_scores=results,pairs=pairs,changes=dict(Counter(p["change"] for p in pairs)))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run")
    parser.add_argument("--verify",action="store_true")
    args = parser.parse_args()
    folder = (BASE/args.run).resolve()
    require(folder.parent==BASE and folder.name==args.run,"invalid run")
    path = folder/"mock_report.json"
    result = score(folder)
    if args.verify:
        require(read(path)==result,"score changed")
    else:
        save(path,result)
    print("Mock only",checksum(path),"live = null")
