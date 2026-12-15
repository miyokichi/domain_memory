"""Independent offline grading after sealing 3E.2 predictions."""
from collections import Counter
import argparse
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from replay_handoff import read
from replay_policy import question_actions
from replay_regression import ARMS, STATES, RESULT, inputs, predictions
from report_investigation import independent
from review_response import OUT, checksum, save
from semantic_proposal import require
from semantic_transfer import digest
from source_reader import ROOT

SCOPE = ROOT/"examples/v03e2/question_scope.json"


def questions(trials):
    # Post-hoc review of this fixed corpus. The previous verdict is used only
    # for comparison, never as a predicate for suppression.
    labels = read(OUT/"question_review.json")
    scope = read(SCOPE)
    records = []
    for trial,t in trials.items():
        oid = t["observation"]
        evidence = read(OUT/"r3"/t["source"])["evidence"]
        if t["guard"]:
            evidence = read(OUT/"rechecks.json")["records"][t["source"]]["evidence"]
        require(t["evidence_sha256"]==(digest(evidence) if evidence else None),"wrong question evidence")
        items = []
        for question in t["A"]["questions"] or []:
            previous,gap,decision,owner = labels[digest([oid,question])]
            support,outside,action = scope[decision]
            known = False
            if evidence and support=="link":
                known = evidence["row"]["status"]=="linked" and len(evidence["matches"])==1
            if evidence and support=="rule":
                known = bool(evidence["measurement"]["mark"]["value"] and evidence["rule"]["text"])
            changes = False if known or outside else None
            if support=="gap" and evidence:
                changes = True
            if not evidence:
                action = "現在版を照合して不足を再判定"
            items.append(dict(trial=trial,observation=oid,question=question,previous=previous,
                              decision=decision,owner=owner,gap=gap,known=known,outside=outside,
                              changes=changes,next_action=action,evidence_sha256=t["evidence_sha256"]))
        records.extend(question_actions(items))
    known = {r["trial"] for r in records if r["known"]}
    outside = {r["trial"] for r in records if r["outside"]}
    needed = {(r["observation"],r["decision"],r["owner"]) for r in records if r["category"]=="needed"}
    counts = Counter(r["category"] for r in records)
    return dict(records=records,total=len(records),both_trials=sorted(known & outside),
                both=sum(r["known"] and r["outside"] for r in records),
                unnecessary=sum(r["known"] or r["outside"] for r in records),
                distinct_needed=len(needed),sent=0,counts=dict(counts),
                previously_needed=sum(r["previous"]=="needed" for r in records),
                suppressed_needed=sum(r["previous"]=="needed" and r["suppress"] for r in records))


def transitions(a,b):
    if a:
        return "maintained" if b else "regressed"
    return "recovered" if b else "unresolved"


def classify(t,mode,bad):
    result = t[mode]
    if t["conversion"]["mode"]=="unavailable":
        return "unavailable"
    if not t["evidence_sha256"]:
        return "no_current_evidence"
    if result.get("failure"):
        return "citation" if "quote" in result["failure"] or "citation" in result["failure"] else "format"
    if any(k in bad for k in ("note","quote","cell","revision","status")):
        return "citation"
    return "semantic" if bad else "ok"


def compare(trials,states,axes):
    attrs, pairs = Counter(), Counter()
    errors = {m:Counter() for m in ("A","B")}
    details = {}
    false_accepts = after_keys = 0
    for trial,t in trials.items():
        if t["source_status"]!="linked":
            continue
        bad = {m:states[t["condition"]][m]["errors"].get(t["observation"],[]) for m in ("A","B")}
        cause = {m:classify(t,m,bad[m]) for m in bad}
        for m in bad:
            errors[m][cause[m]] += 1
        missing = t["conversion"]["mode"]=="unavailable"
        def outcome(a,b):
            return "unavailable" if missing else transitions(a,b)
        pair = outcome(not bad["A"],not bad["B"])
        by_key = {k:outcome(k not in bad["A"],k not in bad["B"]) for k in axes}
        pairs[pair] += 1
        attrs.update(by_key.values())
        changed = t["conversion"]["mode"]=="exact_name"
        after_keys += int(changed and bool(bad["B"]))
        false_accepts += int(changed and t["B"]["action"]["evidence_ok"] and bool(bad["B"]))
        details[trial] = dict(observation=t["observation"],condition=t["condition"],cause=cause,
                              pair=pair,attributes=by_key,errors=bad)
    fields = ("maintained","recovered","regressed","unresolved","unavailable")
    return dict(attributes={k:attrs[k] for k in fields},pairs={k:pairs[k] for k in fields},
                failures={m:dict(count) for m,count in errors.items()},details=details,
                incorrect_after_mapping=after_keys,new_false_acceptances=false_accepts)


def evaluate(folder):
    manifest = read(folder/"manifest.json")
    require(manifest["inputs"]==inputs(),"changed inputs")
    hashes = manifest["files"]
    for name,h in hashes.items():
        require(checksum(folder/name)==h,"prediction changed: "+name)
    cmd = [sys.executable,"-I","-B","-X","utf8",str(ROOT/"v03e2_start/score.py"),str(folder/"scenarios.json")]
    result = subprocess.run(cmd,capture_output=True,encoding="utf8")
    scenarios = json.loads(result.stdout)
    require(result.returncode==int(any(s["failed"] for s in scenarios.values())),"scorer error")

    def grade(name):
        return independent(folder/name,hashes[name],actions=name.endswith("-actions.json"))

    direct = {m:[grade(f"{m}-direct-{i}.json") for i in range(1,4)] for m in ("A","B")}
    axes = [d["temporary_id"] for d in manifest["definition"]["definitions"]]
    report = dict(scenarios=scenarios,direct=direct,scope_sha256=checksum(SCOPE),arms={})
    for arm in ARMS:
        trials = read(folder/f"{arm}.json")
        require(read(folder/f"A-{arm}-actions.json")==read(OUT/f"{arm}_actions.json"),"baseline changed")
        actions = {m:grade(f"{m}-{arm}-actions.json") for m in ("A","B")}
        states = {}
        for condition in STATES:
            group = [t for t in trials.values() if t["condition"]==condition]
            linked = [t for t in group if t["source_status"]=="linked"]
            require(len(linked)==8,"wrong measurement set")
            state = dict(raw_ids=sum(t["conversion"]["mode"]=="canonical" for t in linked),
                         converted=sum(t["conversion"]["mode"]=="exact_name" for t in linked))
            for m in ("A","B"):
                graded = grade(f"{m}-{arm}-{condition}.json")
                metrics = graded["matched_total"]
                ids = {t["observation"] for t in group}
                state[m] = dict(attributes=metrics["attributes"],complete_pairs=metrics["complete_pairs"],
                                errors={k:v for k,v in graded["errors"].items() if k in ids})
            states[condition] = state
        counts = compare(trials,states,axes)
        report["arms"][arm] = dict(**counts,states=states,actions=actions,questions=questions(trials),
            historical_io={k:sum(t[k] for t in trials.values()) for k in ("reads","reuse","guard")},
            stale=Counter(t["revision"]["action"] for t in trials.values() if t["condition"]=="stale"))
    return report


def verify():
    files = read(RESULT/"checksums.json")
    for name,h in files.items():
        require(checksum(RESULT/name)==h,"changed result: "+name)
    with TemporaryDirectory(dir=ROOT) as tmp:
        folder = Path(tmp)/"replay"
        predictions(folder)
        saved = read(RESULT/"manifest.json")
        fresh = read(folder/"manifest.json")
        for manifest in (saved,fresh):
            manifest.pop("replay_seconds")
        require(saved==fresh,"changed replay")
        require(evaluate(folder)==read(RESULT/"scores.json"),"changed score")
    print("Verified",len(files),"files, replay and independent scores. No model calls.")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify",action="store_true")
    if parser.parse_args().verify:
        verify()
    else:
        save(RESULT/"scores.json",evaluate(RESULT))
