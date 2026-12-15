"""Offline only: check sealed hashes and run the supplied scorer in a separate process."""
import sys
from pathlib import Path
import json
from statistics import median
import subprocess

sys.path.insert(0, str(Path(__file__).resolve().parent))
from live import HERE, ROOT, checksum, save
from semantic_proposal import require
from source_meaning import transfer
from source_reader import SYNTHETIC, inspect_book
from e2 import definitions

GRADER = ROOT / "v03e_start/score/score.py"


def read(p):
    return json.loads(p.read_text(encoding="utf-8-sig"))


def independent(path, expected_hash):
    require(checksum(path) == expected_hash, "prediction changed")
    proc = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(GRADER), str(path)],
                          capture_output=True, encoding="utf8", check=False)
    report = json.loads(proc.stdout)
    require(proc.returncode == int(bool(report["errors"])), "grader failed")
    return report


def detail(rows, report, failures):
    truth = read(GRADER.parent / "scoring/expected.json")["rows"]
    truth = {r["id"]:r for r in truth}
    out = []
    for row in rows:
        oid = row["id"]
        gold = truth[oid]
        for axis, answer in gold.get("features", {}).items():
            if axis not in report["errors"].get(oid, []):
                continue
            got = row.get("features",{}).get(axis)
            out.append(dict(id=oid, axis=axis, original=gold["quote"], expected=answer,
                            actual=got, false_assertion=bool(got and got[0] != "unknown" and got!=answer),
                            cause=failures.get(oid,"semantic" if got else "no_valid_output")))
    report["differences"] = out
    report["false_assertions"] = sum(e["false_assertion"] for e in out)
    report["known_regressions"] = sum(e["expected"][0] == "known" for e in out)
    return report


def e2():
    scores = {}
    observed = {}
    for name in ["literal","e2-1","e2-2","e2-3"]:
        log = read(HERE / (name + ".log.json"))
        file = HERE / (name + ".json")
        report = independent(file, log["prediction_sha256"])
        rows = read(file)["rows"]
        if name != "literal":
            for r in rows:
                if r["status"]=="linked":
                    observed.setdefault(r["id"],[]).append(r.get("features"))
        failed = {e["id"]:e.get("detail") or e["cause"] for e in log["responses"] if e.get("error")}
        seconds = [e["seconds"] for e in log["events"]]
        report.update(calls=len(seconds), median_seconds=median(seconds) if seconds else None,
                      failed=failed, citation_errors=sum(v=="not a direct quote" for v in failed.values()))
        scores[name] = detail(rows,report,failed)
        print(name,report["matched_total"],report["errors"],failed,flush=True)
    varied = [key for key, values in observed.items() if any(v!=values[0] for v in values)]
    save("e2-scores.json",dict(scores=scores, varied=varied))


def grade_agent():
    entries = read(HERE / "e3-index.json")
    require(len(entries)==14 and all(checksum(HERE/name)==h for name,h in entries), "agent run changed")
    runs = [read(HERE / name) for name,_ in entries]
    expected = {e["row"]["id"]:e["row"] for e in inspect_book()}
    frozen = definitions()
    details, predictions, failures = [], [], {}
    for run in runs:
        q, a = run["initial"], run["answer"] or {}
        oid = q["id"]
        source = expected[oid]
        requests = [c for c in run["attempts"] if c["name"]=="read_measurement"]
        targeted = any(c["arguments"] == {"id":oid,"cell":q["cell"]} for c in requests)
        linked = source["status"]=="linked"
        acquired = run["retrieved"] == source
        anchor = (acquired or q.get("evidence")==source) and all(
            k in a and a[k]==source[k] for k in ("note","quote","status"))
        item = dict(id=oid, control=run["control"], first=run["attempts"][0] if run["attempts"] else "answer",
                    attempts=len(requests), correct_target=targeted, acquired=acquired,
                    wrong_targets=[c["arguments"] for c in requests if c["arguments"]!={"id":oid,"cell":q["cell"]}],
                    citation_ok=anchor, linked=linked, seconds=run["seconds"], repeats=run["repeats"],
                    calls=len(run["events"]), questions=run["questions"], failure=run.get("failure"),
                    tool_failures=sum(t["role"]=="tool" and not t["succeeded"] for t in run["trace"]))
        details.append(item)
        if run["control"]:
            continue
        row = dict(source, status=a.get("status"), note=a.get("note"), quote=a.get("quote"))
        if not anchor:
            row["status"] = "error"
            failures[oid] = "no verified source or final citation"
        elif linked:
            try:
                values = transfer(frozen, row, lambda _:a["features"])
                row["features"] = {r["attribute"]:[r["status"],r["value"],r["span"][0] if r["span"] else None]
                                   for r in values}
            except (KeyError,ValueError,TypeError) as exc:
                failures[oid] = str(exc)
                item["feature_failure"] = str(exc)
        predictions.append(row)
    tests = [d for d in details if not d["control"]]
    controls = [d for d in details if d["control"]]
    require(len(tests)==12 and len(controls)==2, "wrong split")
    counts = dict(started=sum(d["attempts"]>0 for d in tests),
        targeted=sum(d["correct_target"] for d in tests),
        quotes_obtained=sum(d["acquired"] and d["linked"] for d in tests),
        hold_obtained=sum(d["acquired"] and not d["linked"] for d in tests),
        quotes_final=sum(d["citation_ok"] and d["linked"] for d in tests),
        hold_final=sum(d["citation_ok"] and not d["linked"] for d in tests),
        controls_requeried=sum(d["attempts"]>0 for d in controls),
        control_calls=sum(d["attempts"] for d in controls),controls_cited=sum(d["citation_ok"] for d in controls),
        median_seconds=median(d["seconds"] for d in tests),
        median_control_seconds=median(d["seconds"] for d in controls),
        median_all_seconds=median(d["seconds"] for d in details),
        model_calls=sum(d["calls"] for d in details),tool_requests=sum(d["attempts"] for d in details),
        wrong_targets=sum(len(d["wrong_targets"]) for d in details),
        extra_requests=sum(max(0,d["attempts"]-1) for d in tests),
        repeats=sum(d["repeats"] for d in details),questions=sum(len(d["questions"] or []) for d in details),
        questions_unknown=sum(d["questions"] is None for d in details),sent=0,
        failures=sum(bool(d["failure"]) for d in details),
        tool_errors=sum(d["tool_failures"] for d in details))
    save("e3-answers.json", dict(rows=predictions,sha256=SYNTHETIC,mode="agent_final"))
    file = HERE / "e3-answers.json"
    h = checksum(file)
    save("e3-metrics.json",dict(counts=counts, details=details,prediction_sha256=h))
    scored = detail(predictions,independent(file,h),failures)
    save("e3-scores.json",scored)
    print(counts,scored["matched_total"],scored["errors"])


if __name__=="__main__":
    {"e2":e2,"e3":grade_agent}[sys.argv[1]]()
