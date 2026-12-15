"""Offline evaluation after all prediction processes have exited and outputs are sealed."""
from collections import Counter
from itertools import permutations
import json
from statistics import mean
import subprocess
import sys

from demo_verification import (F, KIT, OUT, checksum, dependencies, pinned, read, require, save)
from verification_answers import patterns
from verification import POLICIES

LABELS = ("correct","wrong","hold")
METHODS = [f"{m}/{b}" for m in POLICIES for b in range(5)]


def transitions(a,b):
    return {f"{x}_to_{y}":sorted(k for k in a if a[k]==x and b[k]==y)
            for x in LABELS for y in LABELS if x!=y}


def changes(rows,field):
    for key,row in rows.items():
        mode,_,w = key.split("/")
        row[field+"_changes"] = {base:transitions(rows[name][field],row[field])
                                 for base,name in (("initial",f"{mode}/0/{w}"),
                                                   ("split2",f"split/2/{w}"))}


def metrics(outputs,targets):
    labels = {k:(outputs[k] if outputs[k] in ("hold","error") else
                 "correct" if outputs[k]==v else "wrong") for k,v in targets.items()}
    tally = Counter(labels.values())
    decided = tally["correct"]+tally["wrong"]
    return dict(labels=labels,correct=tally["correct"],wrong=tally["wrong"],hold=tally["hold"],
                errors=tally["error"],decision_rate=decided/len(labels) if labels else None,
                precision=tally["correct"]/decided if decided else None)


def inspect(row,votes,answers):
    ids = row["remaining"]
    asked = {e["q"] for e in row["log"]}
    counts = Counter(e["kind"] for e in row["log"])
    hidden = {h:sorted(q for q in answers if q not in asked and
                       votes[h][q] not in ("unsure",answers[q])) for h in ids}
    unsure = {h:sorted(q for q in answers if votes[h][q]=="unsure") for h in ids}
    matched = [h for h in ids if not hidden[h] and not unsure[h]]
    status = ("hypothesis_gap" if not ids else "multiple" if len(ids)>1 else
              "hidden_counterexample" if any(hidden.values()) else
              "uncertain" if any(unsure.values()) else "matches_four")
    return dict(asked=len(asked),kinds={k:counts[k] for k in ("split","challenge","shared")},
                status=status,remaining=ids,unchecked=row["unchecked"],hidden=hidden,
                unsure=unsure,matched=matched,can_decide=False,can_publish=False)


def evaluate_archive(folder):
    data = read(folder/"archive_inputs.json")
    gold = read(F/"scoring/key.json")
    answers = read(F/"review/answers.json")
    correct_facts = {k for k,r in data["facts"].items() if r["status"]==gold["rows"][k]["status"]
                     and sorted(r["quotes"])==sorted(gold["rows"][k]["quotes"])}
    results = {}
    for name,row in read(folder/"archive.json").items():
        w = name.split("/")[-1]
        out = row["observations"]
        def expected(card):
            return "include" if card in gold["include"][w] else "exclude"
        targets = {k:expected(r["card"]) for k,r in gold["rows"].items() if r["card"] is not None}
        insufficient = sorted(out.keys()-targets.keys())
        cards = metrics(row["transfer"],{k:expected(k) for k in row["transfer"]})
        info = inspect(row,data["pool"]["votes"],answers[w])
        stats = metrics(out,targets)
        needed = [k for k in insufficient if out[k]=="hold"]
        results[name] = dict(info,**stats,transfer=cards,card_labels=cards["labels"],
                             exact=sum(out[k]==targets.get(k,"hold") for k in correct_facts),
                             unsupported=[k for k in insufficient if out[k] in ("include","exclude")],
                             necessary_holds=needed,blocked_by_gap=not row["remaining"],
                             error_ids=[k for k in out if out[k]=="error"])
    for field in ("labels","card_labels"):
        changes(results,field)
    for row in results.values():
        row["changes"] = row.pop("labels_changes")
    return results


def synthetic(folder,grade):
    rows = read(folder/"synthetic.json")
    outputs = read(folder/"predictions.json")
    source = read(folder/"synthetic_inputs.json")
    answers = read(KIT/"review/branches.json")
    transfer = read(KIT/"scoring/transfer.json")
    expected = read(KIT/"scoring/decisions.json")
    results = {}
    for key,row in rows.items():
        world = key.split("/")[-1]
        info = inspect(row,source["pool"]["votes"],answers[world])
        values = outputs[key]["decisions"]
        labels,groups = {},{k:[] for k in ("correct_numeric","false_numeric","missed_numeric","correct_hold")}
        for case in source["cases"]:
            k = case["id"]
            want = expected[k] if transfer[world][case["card"]]=="include" else None
            if values[k][0]=="HOLD":
                outcome = "missed_numeric" if want else "correct_hold"
                labels[k] = "hold"
            elif values[k]==want:
                outcome = "correct_numeric"
                labels[k] = "correct"
            else:
                outcome = "false_numeric"
                labels[k] = "wrong"
            groups[outcome].append(k)
        require({k:len(v) for k,v in groups.items()}==grade["numeric"][key],"numeric grading mismatch")
        cards = metrics(row["transfer"],transfer[world])
        results[key] = dict(info,groups=groups,numeric=grade["numeric"][key],labels=labels,
                            transfer=cards,card_labels=cards["labels"])
    changes(results,"labels")
    changes(results,"card_labels")
    return results


def stress(folder):
    source = read(folder/"synthetic_inputs.json")["pool"]
    votes = source["votes"]
    worlds = patterns(source["probes"])
    matches = {w:[h for h,r in votes.items() if r==a] for w,a in worlds.items()}
    purposes = read(KIT/"review/branches.json")
    orders = []
    for item in read(folder/"enumerated.json"):
        trials = item["trials"]
        summary = {}
        for method in METHODS:
            s = dict(gap_total=0,gap_detected=0,false_single=0,missed_unresolved=0,
                     matched_single=0,false_gap=0,asked=0,split=0,challenge=0,shared=0)
            for w,known in matches.items():
                trial = trials[method+"/"+w]
                ids = trial["remaining"]
                s["asked"] += len(trial["log"])
                for e in trial["log"]:
                    require(e["answer"]==worlds[w][e["q"]],"answer mismatch")
                    s[e["kind"]] += 1
                if known:
                    s["false_gap"] += not ids
                    s["matched_single"] += len(ids)==1 and ids[0] in known
                else:
                    s["gap_total"] += 1
                    label = "gap_detected" if not ids else "false_single" if len(ids)==1 else "missed_unresolved"
                    s[label] += 1
            for w in purposes:
                s["gap_"+w] = int(not trials[method+"/"+w]["remaining"])
            summary[method] = s
        orders.append(dict(priority=item["priority"],metrics=summary))
    require(len(worlds)==16 and [tuple(x["priority"]) for x in orders]==
            list(permutations(sorted(source["probes"]))),"incomplete priority sweep")
    default = orders[0]["metrics"]
    sensitivity = {}
    for method in METHODS:
        sensitivity[method] = {}
        for k in default[method]:
            values = [x["metrics"][method][k] for x in orders]
            sensitivity[method][k] = [min(values),mean(values),max(values)]
    return dict(stress=default,orders=orders,sensitivity=sensitivity,matched_patterns=matches)


def evaluate(folder):
    meta = read(folder/"manifest.json")
    require(meta["dependencies"]==dependencies(),"dependencies changed")
    for k,h in meta["files"].items():
        require(checksum(folder/k)==h,"unsealed "+k)
    scorer = KIT/"score.py"
    require(checksum(scorer)=="e2f599a09718eb88fc53df02b7855885d0b1ff54f9db4629de30b8bc957f5d5b",
            "scorer changed")
    grade = json.loads(subprocess.check_output([sys.executable,"-I","-S","-B","-X","utf8",
                       str(scorer),str(folder/"predictions.json")]))
    return dict(contract=grade["contract"],independent=grade,
                archive=evaluate_archive(folder) if meta["archive"]["verified"] else None,
                synthetic=synthetic(folder,grade),**stress(folder),manifest_sha256=checksum(folder/"manifest.json"),
                can_decide=False,can_publish=False)


if __name__=="__main__":
    result = evaluate(OUT)
    if sys.argv[1:]==["--verify"]:
        require(result==read(OUT/"scores.json"),"score replay mismatch")
    else:
        require(not sys.argv[1:],"unexpected options")
        save(OUT/"scores.json",result)
    print(result["contract"],len(result["orders"]),"orders")
