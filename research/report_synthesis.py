"""Read only sealed predictions. Reproduction runs the controller as a separate program."""
import argparse,subprocess,tempfile,sys
from pathlib import Path
from itertools import product
from collections import Counter
from phase4_io import (FLAGS,ROOT,KIT,read,store,check,digest,hashed,canonical,verify,location,fields)
from phase4_guard import kit,preserve
from review_phase4a import validate
from audit_space import universe,coord
from audit_questions import audit,inspect_pool,inspect_history,micro

SCORERS=("report_synthesis.py","audit_space.py","audit_questions.py")


def sealed(w):
    m=read(w/"manifest.json")
    parent=location("v04a",m["parent"])
    check(m["gate"]==validate(parent) and m["kit"]==kit() and m["python"]==sys.version.split()[0]
          and all(hashed(ROOT/k)==v for k,v in m["code"].items()),"source drift")
    pool=verify(w,"pool_seal.json")
    check(set(pool["files"])=={"domain.json","pools.json","histories.json","questions.json","withdrawals.json"}
          and all(hashed(w/k)==v for k,v in pool["fixed"].items()),"pool seal")
    projected=verify(w,"prediction_seal.json")
    check(projected["parent"]==hashed(w/"pool_seal.json") and set(projected["files"])=={"predictions.json"},
          "projection seal")
    return parent


def classify(pred,labels,base):
    def label(v,gold):
        return "hold" if v=="hold" else "correct" if v==gold else "wrong"
    check(set(pred)==set(labels)==set(base),"score keys")
    transitions={}
    for k,gold in labels.items():
        check(gold in ("include","exclude"),"bad label")
        transitions[k]=[label(base[k]["answer"],gold),label(pred[k]["answer"],gold)]
    n=Counter(end for start,end in transitions.values())
    decided=n["correct"]+n["wrong"]
    return dict(correct=n["correct"],wrong=n["wrong"],hold=n["hold"],error=0,coverage=decided/len(pred),
                precision=n["correct"]/decided if decided else None,transitions=transitions,
                changed={k:v for k,v in transitions.items() if v[0]!=v[1]})


def score(w):
    parent=sealed(w)
    cfg=read(KIT/"inputs/4b/search.json")
    common=read(KIT/"inputs/common/confirmations.json")
    gold=read(KIT/"scoring/4b.json")
    questions=read(KIT/"inputs/4b/questions.json")["items"]
    cards=read(KIT/"final/cards.json")["items"]
    answers=read(KIT/"responder/answers.json")["answers"]
    domain=universe(cfg)
    acceptance=gold["acceptance"]
    check(read(w/"domain.json")==dict(FLAGS,config=cfg,states=[list(x) for x in domain],version="presence-other-v1")
          and len(domain)==acceptance["states"],"state order")
    def items(name):
        obj=read(w/(name+".json"))
        check(obj==dict(FLAGS,items=obj["items"]),"flags")
        return obj["items"]
    check(questions==items("questions"),"question inputs")
    pools,histories,predictions,withdrawals=map(items,("pools","histories","predictions","withdrawals"))
    plans=read(w/"preflight.json")["plans"]
    purposes=set(cfg["purposes"])
    keys={f"{p}/{method}/{b}" for p,method,b in product(purposes,cfg["policies"],cfg["budgets"])}
    check(set(pools)==purposes==set(plans)==set(answers)==set(gold["primary"]) and
          keys==set(histories)==set(predictions) and len(keys)==acceptance["policy_budget_purpose_runs"] and
          set(withdrawals)=={k for k,h in histories.items() if len(h)>1},"missing or extra trial")
    columns={q["id"]:domain.index(coord(cfg,q["methods"])) for q in questions}
    check(len(columns)==4 and len(cards)==len({r["id"] for r in cards})==acceptance["final_cards_per_run"],"IDs")
    summary={}
    pool_counts={}
    fixed={k:hashed(w/k) for k in ("manifest.json","preflight.json")}
    for p in sorted(purposes):
        rows=common["purposes"][p]
        check(len(rows)==acceptance["initial_evidence_per_purpose"] and
              len({coord(cfg,r["methods"]) for r in rows+questions+cards})==len(domain)
              and set(answers[p])==set(columns),"overlap")
        vectors=inspect_pool(p,pools[p],plans[p],cfg,common)
        if p==acceptance["must_split_initially_for"]:
            check(len({v[columns[acceptance["main_probe"]]] for v in vectors.values()})==2,"missing split")
        pool_counts[p]=dict(combinations=plans[p]["combinations"],masks=plans[p]["masks"],groups=len(vectors))
        for key in sorted(keys):
            purpose,policy,b=key.split("/")
            if purpose!=p:continue
            h=histories[key]
            live,info,locks=inspect_history(w,key,h,withdrawals.get(key),pools[p]["pool"],vectors,
                                            questions,columns,answers[p])
            fixed.update(locks)
            result=predictions[key]
            fields(result,"snapshot predictions audit")
            check(result["snapshot"]==h[-1]["before"]["snapshot_id"],"outdated")
            expected={}
            for card in cards:
                i=domain.index(coord(cfg,card["methods"]))
                pos=sum(v[i]=="1" for v in live.values())
                value="hold"
                if live and pos in (0,len(live)):value="include" if pos else "exclude"
                basis="no_candidate" if not live else "disagreement" if value=="hold" else "unanimous_hypothesis"
                expected[card["id"]]=dict(answer=value,basis=basis,state=i)
            check(result["predictions"]==expected,"projection")
            job=dict(features={k:cfg[k] for k in ("known_symbols","other_counts")},
                     vectors=[live[k] for k in sorted(live)],cards=cards)
            audit(result["audit"],["rule_space.py","question_plan.py","project_synthesis.py"],job,expected)
            base=predictions[f"{p}/{policy}/0"]["predictions"]
            a=gold["primary"][p]
            alt=dict(a,**gold["counterfactual_overrides"][p])
            summary[key]=dict(info,primary=classify(expected,a,base),counterfactual=classify(expected,alt,base),
                              prediction_hash=digest(expected))
    check(fixed==read(w/"pool_seal.json")["fixed"],"lock coverage")
    checks=micro(gold["postseal_microchecks"])
    seal=hashed(w/"predictions.json")
    return dict(FLAGS,scorers={k:hashed(ROOT/k) for k in SCORERS},source=hashed(KIT/"scoring/4b.json"),
                parent=hashed(parent/"gate.json"),primary_source=seal,counterfactual_source=seal,
                checks=checks,pools=pool_counts,trials=summary,locks=len(fixed)-2,passed=True)


def markdown(r):
    lines=["# 4B 合成確認からの記載可否の予測","",
           "実行は合成データに限定。未承認の仮説予測であり、使用資格・数値判断・公開権限はない。",
           "24状態の全ベクトルと代表形、質問の選択前記録、回答・棄却・撤回、最終投影を独立に照合した。",""]
    for p,row in r["pools"].items():
        lines.append(f"- {p} は項 {row['masks']} 種、組合せ {row['combinations']:,} 通り、初期 {row['groups']} 群。")
    lines+=["","各行は同じ8入力の再評価。質問順はすべて識別質問。費用は合成照会数と同じで、実送信は0件。",
            "未照会欄の各問で一部の候補が誤った。一致したまま誤った問は0件。詳細と候補IDは scores.json に保存した。",
            "成績は正答 / 誤り / 保留 / エラー。判断率の分母は8、判断時精度の分母は保留を除く予測件数。分母0なら算出不能。",
            "差分欄は上限0で保留し、今回初めて予測したカード。主条件ではすべて正答。反実仮想は同一予測のラベルだけを変えた。","",
            "|目的/方式/上限|初期→残存|順序|費用|事実|未照会の相違|主条件|判断率|精度|差分|反実仮想|精度|停止|",
            "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    def count(x):return "/".join(str(x[k]) for k in ("correct","wrong","hold","error"))
    def pct(x):return "算出不能" if x is None else f"{x:.1%}"
    def names(xs):return ",".join(xs) or "—"
    for k,t in r["trials"].items():
        a,b=t["primary"],t["counterfactual"]
        row=[k,f'{t["initial"]}→{t["remaining"]}',names(t["questions"]),t["cost"],t["facts"],
             names(sorted(t["unasked"])),count(a),pct(a["coverage"]),pct(a["precision"]),names(sorted(a["changed"])),
             count(b),pct(b["precision"]),t["stop"]]
        lines.append("|"+"|".join(map(str,row))+"|")
    lines+=["","全回答に整合する群はM4で30群、N9で1群。どちらも主系列では最後まで分裂問が残り、3方式の優劣は不明。",
            "小試験ではsplitとchallengeがi,jを選んで1群を残し、reserveがi,kで共通前提を反証して0群になった。",
            "反実仮想でN9のf04は全方式・全予算で誤る。M4の変更対象3件は保留のまま。候補の一意性は正しさの保証にならない。",
            "3Hと一部同型の構造を含む開発用比較で、独立240件の盲検や実務への一般化試験ではない。",""]
    return "\n".join(lines).encode()


def replay(w,parent):
    with tempfile.TemporaryDirectory(dir=ROOT) as t:
        tmp=Path(t)/"run_replay"
        for stage in ("collect","project"):
            subprocess.run([sys.executable,"-B","demo_synthesis.py","--stage",stage,
                            "--run",str(tmp),"--from-4a",parent.name],cwd=ROOT,check=True)
        sealed(tmp)
        for f in tmp.iterdir():
            check(hashed(f)==hashed(w/f.name),"replay drift "+f.name)
        check(score(tmp)==read(w/"scores.json"),"rescore drift")


def report(w,verify_only):
    parent=sealed(w)
    if verify_only:replay(w,parent)
    scores=score(w)
    files={"scores.json":canonical(scores)+b"\n","comparison.md":markdown(scores),
           "preservation.json":canonical(preserve(parent))+b"\n"}
    check(sealed(w)==parent,"changed during scoring")
    for name,data in files.items():
        if verify_only:check((w/name).read_bytes()==data,"changed "+name)
        else:
            with (w/name).open("xb") as f:f.write(data)
    if verify_only and (w/"gate.json").exists():
        g=read(w/"gate.json")
        check(g["pass"] and g["run"]==w.name and g["digest"]==digest({k:v for k,v in g.items() if k!="digest"})
              and all(hashed(w/k)==v for k,v in g["files"].items())
              and all(hashed(ROOT/k)==v for k,v in g["code"].items()),"gate drift")
    print("independent",scores["pools"],scores["locks"],scores["checks"],"replayed",verify_only)


if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("--run",required=True)
    ap.add_argument("--verify",action="store_true")
    a=ap.parse_args()
    w=location("v04b",a.run)
    try:report(w,a.verify)
    except Exception as exc:
        if not a.verify and w.exists() and not (w/"scores.json").exists() and not (w/"scoring_error.json").exists():
            store(w/"scoring_error.json",dict(FLAGS,status="error",reason=str(exc),score=None))
        raise
