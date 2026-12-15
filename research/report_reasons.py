"""Post-seal Phase 3F.1 grading, separate from reason_replay.py and all inference."""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from demo_discovery import KIT
from reason_replay import (ARMS, INDEX, LIVE, MODES, OUT, PACK, ROOT, checksum,
                           locked, predict, read, records, require, save)

SCORER = "57629ef5f1e15a828ae5529a24c835417248ee830a0d84eb9443c9054f7c2a36"
CONTRACT_SCORER = "ba75978763e02392561c1082970edd6c57143b98123ccd9525c970613f904cde"
KINDS = ("nonempty","null","absent","blank","wrong_type")


def ratio(n,d):
    return n/d if d else None


def archive():
    hashes = locked(LIVE/"checksums.json",INDEX)
    for name,h in hashes.items():
        require(checksum(LIVE/name)==h,"changed live01: "+name)
    return len(hashes)


def independent(script,expected,*paths):
    require(checksum(script)==expected,"scorer changed")
    proc = subprocess.run([sys.executable,"-I","-B","-S","-X","utf8",str(script),*map(str,paths)],
                          capture_output=True,encoding="utf8")
    require(not proc.returncode,proc.stderr or proc.stdout)
    return json.loads(proc.stdout)


def reason_counts(traces):
    counts = {}
    for status in ("known","novel","unknown"):
        stats = {k:dict(rows=0,responses=0) for k in KINDS}
        for t in traces:
            kinds = Counter(v["reason_kind"] for v in t["raw"].values() if v["row"]["status"]==status)
            for k,n in kinds.items():
                stats[k]["responses"] += 1
                stats[k]["rows"] += n
        counts[status] = stats
    return counts


def evaluate_arm(folder,mode,arm,trace,targets):
    path = folder/f"{mode}-{arm}.json"
    s = independent(KIT/"score.py",SCORER,LIVE/"frozen.json",path)
    require(s["arm"]==arm and s["anchored"]==[2,2],"unexpected alignment")
    if mode=="A":
        original = read(LIVE/"scores.json")["scores"][arm]
        require(all(original[k]==v for k,v in s.items()),"original grade mismatch")
    failures = {(r["obs"],r["axis"]):r["reason"] for r in s["failures"]}
    aligned = {ids[0]:int(i) for i,ids in s["alignment"].items() if len(ids)==1}
    predictions = read(path)["rows"]
    require(predictions==[r for t in trace for r in t["rows"]],"trace mismatch")
    observations = {t["obs"]:t for t in trace}
    rows,unknown = {},Counter()
    for r in predictions:
        obs,key = r["obs"],r["attribute"]
        axis = aligned[key]
        bad = failures.get((obs,axis))
        verdict = "error" if r["status"]=="error" else ("wrong" if bad else "correct")
        target = targets["targets"][obs][axis]
        expected = "unknown" if target is None else (
            "known" if target in targets["vocab"][axis] else "novel")
        if expected=="unknown":
            unknown[verdict] += 1
        t = observations[obs]
        rows[obs,key] = dict(obs=obs,attribute=key,target=target,expected=expected,
                            verdict=verdict,reason=bad,status=r["status"],
                            violation=t["violations"].get(key),collateral=key in t["collateral"])
    require(len(rows)==32 and sum(unknown.values())==7,"row coverage")
    counts = Counter(t["state"] for t in trace)
    hits,total = s["end_to_end"]
    return dict(score=s,valid_rows=total-s["all_errors"],wrong=total-hits-s["all_errors"],
                responses={k:counts[k] for k in ("ok","partial","invalid")},
                non_error_accuracy=ratio(hits,total-s["all_errors"]),
                unknown=dict(correct=unknown["correct"],asserted=unknown["wrong"],error=unknown["error"]),
                collateral=[r for r in rows.values() if r["collateral"]],rows=list(rows.values())),rows


def step(before,after):
    require(before.keys()==after.keys(),"unpaired methods")
    changed = []
    for key,old in before.items():
        new = after[key]
        if old["verdict"]!=new["verdict"]:
            changed.append(dict(obs=key[0],attribute=key[1],before=old["verdict"],after=new["verdict"],
                                previously_collateral=old["collateral"]))
    return dict(changed=changed,counts=Counter(r["before"]+"_to_"+r["after"] for r in changed))


def pairing(brief,full):
    require(brief.keys()==full.keys(),"unpaired arms")
    pairs = []
    for key in brief:
        a,b = brief[key]["verdict"],full[key]["verdict"]
        if "error" in (a,b):
            label = "error_present"
        elif a==b:
            label = "both_"+a
        else:
            label = "improved" if b=="correct" else "regressed"
        pairs.append(dict(obs=key[0],attribute=key[1],brief=a,full=b,change=label))
    return dict(counts=Counter(p["change"] for p in pairs),pairs=pairs)


def analyze(folder):
    manifest = read(folder/"manifest.json")
    require(manifest["source_index"]==INDEX and manifest["replay_code"]==checksum(ROOT/"reason_replay.py"),
            "input mismatch")
    expected = {"contracts.json"} | {f"{m}-{name}.json" for m in MODES for name in (*ARMS,"audit")}
    require(expected==manifest["files"].keys(),"incomplete seal")
    for name,h in manifest["files"].items():
        require(checksum(folder/name)==h,"changed prediction: "+name)
    count = archive()
    contracts = independent(PACK/"score.py",CONTRACT_SCORER,folder/"contracts.json")
    data = read(folder/"contracts.json")
    local = [k for k,v in data.items() if v["C"]!=v["D"]]
    targets = read(KIT/"scoring/key.json")
    modes,by_mode,pairs,raw,reasons = {},{},{},{},{}
    for m in MODES:
        logs = read(folder/f"{m}-audit.json")
        modes[m],by_mode[m] = {},{}
        for arm in ARMS:
            traces = [t for t in logs if t["arm"]==arm]
            require(len(traces)==16,"missing session")
            if m=="A":
                reasons[arm] = reason_counts(traces)
                raw.update({(arm,t["obs"]):t for t in traces})
            require(all(t["body_sha256"]==raw[arm,t["obs"]]["body_sha256"] for t in traces),"changed body")
            modes[m][arm],by_mode[m][arm] = evaluate_arm(folder,m,arm,traces,targets)
        pairs[m] = pairing(**by_mode[m])
    steps = {a+b:{arm:step(by_mode[a][arm],by_mode[b][arm]) for arm in ARMS}
             for a,b in zip(MODES,MODES[1:])}
    sources = {r["obs"]:r for r in records("transfer")}
    definitions = {d["temporary_id"]:d for d in read(LIVE/"frozen.json")["definitions"]}
    novel = []
    for arm in ARMS:
        for key,row in by_mode["A"][arm].items():
            if row["expected"]!="novel":
                continue
            obs,attr = key
            t = raw[arm,obs]
            novel.append(dict(arm=arm,source=sources[obs],response=t["source"],raw=t["raw"][attr],
                              frozen=definitions[attr],expected_value=row["target"],
                              results={m:by_mode[m][arm][key] for m in MODES}))
    require(len(novel)==8 and archive()==count,"changed archive or novel coverage")
    return dict(contracts=contracts,contract_isolation_changes=local,archive_files=count,
                manifest_sha256=checksum(folder/"manifest.json"),scorer_sha256=SCORER,
                reasons=reasons,modes=modes,steps=steps,paired=pairs,novel=novel)


def comparison(data):
    labels = {"correct":"正解","wrong":"誤答","error":"エラー"}
    lines = ["# 転移64行の再生結果", "",
             "エラーに付く「同時棄却」は、その属性自体は有効でも、同じ応答内の別属性が原因で棄却された行です。"
             "各リンク先は再解析前の原回答です。"]
    for arm in ARMS:
        lines += ["", "## "+arm,"","|観測|属性|期待|原状態|理由欄|A|B|C|D|","|---|---|---|---|---|---|---|---|---|"]
        by_mode = {m:{(r["obs"],r["attribute"]):r for r in data["modes"][m][arm]["rows"]} for m in MODES}
        for t in read(OUT/"A-audit.json"):
            if t["arm"]!=arm:
                continue
            for key,v in t["raw"].items():
                obs=t["obs"]
                link=f"[{obs}](../../v03f/live01/{t['source']})"
                cols=[link,key,by_mode["A"][obs,key]["expected"],v["row"]["status"],v["reason_kind"]]
                for m in MODES:
                    row=by_mode[m][obs,key]
                    cols.append(labels[row["verdict"]]+("（同時棄却）" if row["collateral"] else ""))
                lines.append("|"+"|".join(cols)+"|")
    return "\n".join(lines)+"\n"


def verify():
    manifest = read(OUT/"manifest.json")
    for name,h in manifest["files"].items():
        require(checksum(OUT/name)==h,"changed saved prediction: "+name)
    with TemporaryDirectory(dir=ROOT) as tmp:
        folder=Path(tmp)/"reproduced"
        predict(folder)
        require(read(folder/"manifest.json")==manifest,"replay changed")
        result=analyze(folder)
        require(result==read(OUT/"analysis.json"),"grading changed")
        require(comparison(result)==(OUT/"rows.md").read_text(encoding="utf8"),"row report changed")
    print("Original archive, four replays, independent scores and diagnostics verified.")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify",action="store_true")
    if parser.parse_args().verify:
        verify()
    else:
        result=analyze(OUT)
        save(OUT/"analysis.json",result)
        with (OUT/"rows.md").open("x",encoding="utf8",newline="\n") as stream:
            stream.write(comparison(result))
