"""Independent scoring of sealed predictions and review of proposed questions."""
import json
from statistics import median
import subprocess
import sys

from replay_handoff import read
from review_response import OLD, OUT, archived, checksum, save
from semantic_proposal import require
from semantic_transfer import digest
from source_reader import ROOT, SYNTHETIC, workbook

ARMS = ("agent","controlled")
STATES = ("empty","fresh","stale")


def independent(path, fingerprint, *, actions=False):
    require(checksum(path)==fingerprint, "changed prediction")
    script = "v03e1_start/score.py" if actions else "v03e_start/score/score.py"
    proc = subprocess.run([sys.executable,"-I","-B","-X","utf8",str(ROOT/script),str(path)],
                          capture_output=True,encoding="utf8")
    if not proc.stdout:
        raise RuntimeError(proc.stderr)
    result = json.loads(proc.stdout)
    require(proc.returncode == (0 if actions else int(bool(result["errors"]))), "unexpected scoring failure")
    return result


def direct_scores(folder):
    runs = read(folder/"r1/manifest.json")["runs"]
    original = read(OLD/"e2-scores.json")["scores"]
    result = []
    for run in runs:
        i = run["trial"]
        scores = independent(folder/f"r1/trial-{i}.json", run["prediction_sha256"])
        trace = run["trace"]
        result.append(dict(trial=i,plain=sum(t.get("method")=="plain" for t in trace),
                           fenced=sum(t.get("method")=="single_fence" for t in trace),
                           failures=sum("error" in t for t in trace),
                           original=original[f"e2-{i}"]["matched_total"],
                           past_replay=read(OLD/f"e2-{i}-replay.scores.json")["matched_total"],
                           result=scores))
    return result


def review_questions(stats, labels):
    """A manual, offline review. Count distinct needs within an observation and a trial."""
    rows, seen, portfolio = [], set(), {}
    for d in stats:
        oid = d["raw"]["observation"]
        for text in d["questions"] or []:
            key = digest([oid,text])
            category, gap, proof, owner = labels[key]
            require(category in ("needed","known","explanation","outside") and all([gap,proof,owner]),
                    "review required")
            need = (gap,proof,owner)
            if category=="needed":
                if (d["trial"],need) in seen:
                    category = "duplicate"
                seen.add((d["trial"],need))
                group = portfolio.setdefault((oid,need),dict(observation=oid,
                            reason=gap,evidence=proof,owner=owner,trials=[],question=text))
                if d["trial"] not in group["trials"]:
                    group["trials"].append(d["trial"])
            rows.append(dict(trial=d["trial"],observation=oid,text=text,category=category,
                             reason=gap,evidence=proof,owner=owner))
    return dict(raw=len(rows),unavailable=sum(d["questions"] is None for d in stats),
                requested_decisions=len(seen),distinct_by_observation=len(portfolio),
                known=sum(r["category"]=="known" for r in rows),
                duplicate=sum(r["category"]=="duplicate" for r in rows),
                explanation=sum(r["category"]=="explanation" for r in rows),
                outside=sum(r["category"]=="outside" for r in rows),sent=0,records=rows,
                proposals=list(portfolio.values()))


def score(folder, labels):
    audit = read(folder/"audit.json")
    require(checksum(folder/"rechecks.json")==audit["guard_sha256"], "guard changed")
    archived()
    workbook()
    result = dict(r1=direct_scores(folder),workbook_sha256=SYNTHETIC,methods={})
    for arm in ARMS:
        stats = audit["methods"][arm]
        name = arm+"_actions.json"
        s = independent(folder/name,audit["outputs"][name],actions=True)
        raw = read(folder/name)["rows"]
        require(len(stats)==len(raw)==28, "coverage")
        s["questions"] = review_questions(stats,labels)
        s["runtime"] = dict(requests=sum(r["calls"] for r in stats),http_errors=sum(r["http_errors"] for r in stats),
            failures=sum(bool(r["failure"]) for r in stats),
            repeats=sum(r["repeats"] for r in stats),cache_hits=sum(r["hits"] for r in stats),
            followups=sum(r["followup"] for r in stats),reads=sum(r["reads"] for r in raw),
            raw_reads=sum(r["raw"]["reads"] for r in stats),
            seconds=sum(r["seconds"]+r["followup_seconds"] for r in stats),
            median_seconds=median(r["seconds"]+r["followup_seconds"] for r in stats),
            agent_median=median(r["seconds"] for r in stats),
            guard_seconds=sum(r["followup_seconds"] for r in stats))
        s["conditions"] = {}
        for state in STATES:
            name = arm+"_"+state+".json"
            sub = independent(folder/name,audit["outputs"][name])
            group = [(r,d) for r,d in zip(raw,stats) if d["condition"]==state]
            s["conditions"][state] = dict(
                attributes={k:sub["matched_total"][k] for k in ("attributes","known","novel","unknown","complete_pairs")},
                linked=sub["matched_total"]["linked"],
                available=sum(d["verified"] and d["status"]=="linked" for _,d in group),
                citations=sum(d["citation_match"] and d["status"]=="linked" for _,d in group),
                errors={k:v for k,v in sub["errors"].items() if k in {r["observation"] for r,_ in group}},
                model_requests=sum(r["attempts"] for r,_ in group),
                skips=sum(r["intent"]=="skip" for r,_ in group),
                unobserved=sum(r["intent"]=="unobserved" for r,_ in group),
                reads=sum(r["reads"] for r,_ in group),
                cache_hits=sum(d["hits"] for _,d in group),guard_reads=sum(d["followup"] for _,d in group),
                median_seconds=median(d["seconds"]+d["followup_seconds"] for _,d in group))
        result["methods"][arm] = s
    result["previous"]=read(OLD/"e3-metrics.json")["counts"]
    # Compare the same target and initial request across the two live sessions.
    pairings = []
    actions = {r["trial"]:r for r in read(folder/"controlled_actions.json")["rows"]}
    for a,b in zip(*(audit["methods"][arm] for arm in ARMS)):
        trial = a["trial"]
        require(trial==b["trial"],"unpaired trial")
        x,y = (read(folder/"r3"/f"{arm}-{trial}.json") for arm in ARMS)
        require(x["events"][0]["request_sha256"]==y["events"][0]["request_sha256"],
                "different first prompts")
        pairings.append(dict(trial=trial,observation=x["initial"]["id"],condition=a["condition"],
            initial_sha256=x["events"][0]["request_sha256"],intent_changed=a["raw"]["intent"]!=b["raw"]["intent"],
            before=a["raw"]["evidence_ok"],after=actions[trial]["evidence_ok"]))
    result["paired"]=pairings
    return result


if __name__=="__main__":
    scores = score(OUT,read(OUT/"question_review.json"))
    save(OUT/"scores.json",scores)
    for method, report in scores["methods"].items():
        print(method,report["runtime"],report["system_end_to_end"])
