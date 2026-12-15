"""Independent 4A checks. No imports from evidence, resume or prediction controller."""
import argparse,subprocess,sys
from decimal import Decimal
from phase4_io import ROOT,KIT,FLAGS,check,digest,hashed,read,location,verify,store
from phase4_guard import kit,preserve


def independently_score(folder):
    seal=verify(folder)
    for name,h in seal["prior"].items():check(hashed(folder/name)==h,"prior changed")
    manifest=read(folder/"manifest.json")
    check(manifest["kit"]==kit() and all(hashed(ROOT/k)==v for k,v in manifest["code"].items()),"input drift")
    g=read(KIT/"scoring/4a.json")
    spec=g["test_cases"]
    cases=read(KIT/"inputs/4a/cases.json")
    ids={c["id"]:c for c in cases["cases"]}
    rows=read(folder/"predictions.json")
    base=read(folder/"baseline.json")
    effects=read(folder/"impact.json")
    history=read(folder/"snapshots.json")
    supports=read(folder/"supports.json")
    old=read(ROOT/"results/v03h/live01/numeric.json")
    failures=[]
    def test(ok,msg):
        if not ok:failures.append(msg)
    test(set(rows)=={"A1","A2","A3","A4","N9"} and len(ids)==20,"keys")
    test(base["valid"]==4 and base["fit"]==0 and base["s14"]=="evidence_conflict"
         and base["p_unknown"]==["P01","P02","P03"],"legacy")
    test(set(base["timeouts"])==set(g["baseline_unmeasured"]) and
         all(x==dict(error="TimeoutError",metrics=None,seconds=x["seconds"]) for x in base["timeouts"].values()),"timeouts")
    for k,arm in (("l7","L7/control"),("m4","M4/minus")):
        test(set(base[k])==ids.keys() and base[k]==old[arm]["extended"]["rows"],"legacy source "+k)
    test(sorted(k for k,r in base["l7"].items() if r["pair"][0]!="HOLD")==g["protected_L7_numeric_ids"],"L7")
    actual={"A0":[k for k,r in base["m4"].items() if r["pair"][0]!="HOLD"]}
    invalid=spec["invalid_input_hold_reasons"]
    test(all(base["m4"][k]["reason"]==v for k,v in invalid.items()),"A0 reasons")
    conf={r["id"]:r for r in read(KIT/"inputs/common/confirmations.json")["purposes"]["M4"]}
    event=read(KIT/"inputs/4a/events.json")["streams"]["main"][0]
    for mode,entries in rows.items():
        test(entries.keys()==ids.keys(),mode+" coverage")
        if mode!="N9":actual[mode]=[]
        for k,r in entries.items():
            label=mode+"/"+k
            source=ids[k]
            test(not r["can_publish"] and not r["can_decide"] and r["source"]==source and
                 r["rule"]==cases["rule"] and r["scope"]["purpose"]==("N9" if mode=="N9" else "M4"),label+" scope")
            prediction=spec["A2_predictions_only"].get(k,"unknown") if mode=="A2" and k not in invalid else None
            entry=spec["A3_entries"].get(k,"unknown") if mode=="A3" else "unknown"
            if k in invalid:entry="not_evaluated"
            expected=spec["A3_numeric"].get(k) if mode=="A3" else None
            pair=[expected["result"],expected["margin_nm"]] if expected else None
            why=invalid.get(k,{"include":"compared","exclude":"not_eligible","unknown":"unresolved"}.get(entry))
            test(r["analysis_prediction"]==prediction and r["entry"]==entry and r["numeric"]==pair
                 and r["reason"]==why and r["usage"]==("eligible" if expected else "not_evaluated" if k in invalid else why)
                 and r["selected"]==(source["ref"] if expected else None),label+" outcome")
            path=[]
            if entry in ("include","exclude"):
                group=expected["support"] if expected else spec["A3_J02_support"]
                path=[dict(ids=group,answer=entry,refs=[conf[group[0]]["ref"],event["ref"]])]
            test(r["paths"]==path==supports[mode]["paths"][k],label+" support")
            if expected:
                margin=Decimal(source["value"])*(1000 if source["unit"]=="µm" else 1)-Decimal(cases["rule"]["minimum_nm"])
                test(source["ref"]==expected["ref"] and Decimal(pair[1])==margin,label+" arithmetic")
            if r["numeric"] is not None and mode!="N9":
                if expected and pair==r["numeric"] and r["paths"]==path and k in g["denominator_ids"]:
                    actual[mode].append(k)
                else:failures.append(label+" unexpected numeric")
        test(effects[mode]["verified"],mode+" incremental")
        s=history[mode]
        test(s["commit"]==digest({k:v for k,v in s["state"].items() if k!="head"}),mode+" hash")
    for k,name in (("entry","A3_to_A4_changed_entries"),("numeric","A3_to_A4_lost_numeric")):
        changes=sorted(i for i in ids if rows["A3"][i][k]!=rows["A4"][i][k])
        test(changes==effects["A4"][k]==spec[name],k+" withdrawal")
    test(history["A3"]["parent"]=="A1" and history["A2"]["parent"]=="A1" and
         history["A4"]["parent"]=="A3" and history["current"]["M4"]==history["A4"]["commit"],"chain")
    counts={k:dict(expected=n,actual=len(actual[k]),delta=len(actual[k])-n,ids=sorted(actual[k]))
            for k,n in g["expected_recovery_counts"].items()}
    test(not any(r["delta"] for r in counts.values()),"counts")
    return dict(FLAGS,passed=not failures,failures=failures,counts=counts,denominator=g["denominator_ids"],
                unmeasured=base["timeouts"],withdrawn=effects["A4"]["numeric"],L7=g["protected_L7_numeric_ids"],
                evidence_changes=effects["A4"]["entry"],seal=hashed(folder/"seal.json"),scorer=hashed(ROOT/"report_recovery.py"))


def summary(result):
    lines=["# 4A　事前期待と独立採点","", "| 条件 | 期待 / 7 | 実績 / 7 | 差 | 根拠付き回復 |","|---|---:|---:|---:|---|"]
    for k,r in result["counts"].items():
        lines.append(f"| {k} | {r['expected']} | {r['actual']} | {r['delta']} | {', '.join(r['ids']) or 'なし'} |")
    if result["passed"]:
        lines.extend(["","A0は3HのM4/minusを保存応答から再生。形式有効4案、証拠整合0案。M4/fullとN9両条件はタイムアウトで評価不能。L7の固定対照4件を維持。","",
          "A1は直接一致なし。A2の構造予測は可3件・不可1件・未確定4件。数値判定には使っていない。",
          "A3は元確認とev01が両方有効なときに限り、J01・J03・J08を現資料の実測からそれぞれ+5、0、+1 nmでOKとした。J02は記載不可で保留。誤断定0件。",
          "A4でev01を撤回。記載可否4件が未確定に戻り、数値3件を再保留。残る16件の出力は不変。N9別枝への適用0件。J09〜J20は入力ゲートで保留。",
          "限定置換は合成の確認を与えた効果である。実業務に使える権限を持たず、一般規則の発見も示さない。"])
    else:lines.append(str(result["failures"]))
    return "\n".join(lines)+"\n"


def main(folder,again):
    score=independently_score(folder)
    if again:
        check(read(folder/"scores.json")==score and score["passed"],"grading drift")
        subprocess.run([sys.executable,"-B","demo_recovery.py","--run",folder.name,"--replay"],cwd=ROOT,check=True)
        check(read(folder/"preservation.json")==preserve(folder),"preservation")
        check((folder/"comparison.md").read_text(encoding="utf8")==summary(score),"comparison")
    else:
        store(folder/"scores.json",score)
        with (folder/"comparison.md").open("x",encoding="utf8") as f:f.write(summary(score))
    print(score["counts"],score["failures"])
    check(score["passed"],"4A failures")


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--run",required=True)
    p.add_argument("--verify",action="store_true")
    opt=p.parse_args()
    main(location("v04a",opt.run),opt.verify)
