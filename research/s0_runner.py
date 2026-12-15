"""Sealed-input scoring worker. No production reasoning, training or inference modules."""
import sys,os
from pathlib import Path
from hashlib import sha256
if __name__=="__main__" and sys.flags.isolated:
    sys.path.insert(0,str(Path(__file__).resolve().parent))
from phase4_io import FLAGS,check,parse,digest,canonical
from s0_metrics import metrics,check_anchors,conditions,TRACKS,ARMS
from s0_integrity import audit_archive,transfer_check,full_counterfactual,issue,state,trial_config


def controls():
    c=trial_config("G0","D32")
    a=dict(methods=["test-a"],answer="include")
    b=dict(a,answer="exclude")
    check(issue(c,[a,b])=="evidence_conflict" and
          issue(c,[a,dict(b,methods=["test-b"])])=="representation_gap" and
          issue(c,[],complete=False)=="search_incomplete" and
          issue(c,[],failed=True)=="error" and issue(c,[],0)=="hypothesis_gap","C09 controls")
    for methods,complete in [(["x"],False),(["x","x"],True),(list("ijkl"),True)]:
        try:state(c,methods,complete)
        except ValueError:continue
        raise ValueError("C06 invalid methods accepted")


def evaluate(job,labels,anchors,mode):
    controls()
    if mode=="mock":
        n=check_anchors(anchors,job["expected"])
        return dict(FLAGS,fixture=True,anchors_checked=n,
                    metrics=metrics(job["trials"],labels,job["prediction_hash"]))
    check(mode=="official","mode")
    expected,dx,seeds=audit_archive(job)
    n=check_anchors(anchors,expected)
    trials=transfer_check(job)
    result=metrics(trials,labels,job["prediction_hash"])
    old=full_counterfactual(job,seeds)
    check(len(trials)==27 and n==36 and len(dx)==9,"incomplete inspection")
    checks={
        "C01":"4A/4B gates, precheck of 358 tests and protected hashes",
        "C02":"G0 D24 independently reconstructed at 12 and 16 confirmations",
        "C03":"four-negative cover, single deletions and global fit",
        "C04":"exact grammar, literal widths, OR cap and rank",
        "C05":"purpose-specific evidence and teaching exposure",
        "C06":"full D32, D24 restrictions and invalid controls",
        "C07":"36 independent vector sets including all 27 prefixes",
        "C08":"18 precommit partitions, actual survivor and rejection IDs",
        "C09":"gap, collision, conflict, incomplete and error controls",
        "C10":"21 reconstructed withdrawals, head checks and untouched branches",
        "C11":"6 unique sealed state indices disjoint from 26 excluded states",
        "C12":"release hashes, exposed inputs, no-score preseal replay and frozen votes",
        "C13":"162 rows shared between both conditions, constants and nulls",
        "C14":"M4 isolated from N9, unanimous votes only",
    }
    return dict(FLAGS,fixture=False,anchors_checked=n,anchors=expected,diagnostic=dx,
                legacy_counterfactual=old,metrics=result,checks=checks,
                prediction_hash=job["prediction_hash"])


def render(out):
    lines=["# Phase 4C 独立採点","",
           "6入力を27条件で反復した。W4は診断対照。f04と追加確認は転移成績から除外した。",
           "正答率はC/6、判断率は(C+W)/6、判断時精度はC/(C+W)、完了率は(6−F)/6。分母0と全件失敗時の成績は算出不能。","",
           "## 表現可能性","",
           "|枝・文法|D24群数|f04可|f04不可|最小リテラル数|","|---|---:|---:|---:|---:|"]
    for key,z in sorted(out["diagnostic"].items()):
        lines.append(f'|{key}|{z["total"]}|{z["include"]}|{z["exclude"]}|{z["minimum"]}|')
    lines+=["","既知16件と旧反実仮想8件の全24状態に一致する規則を持つ文法は、"+
            ("、".join(a for a,v in out["legacy_counterfactual"].items() if v["exact_possible"]) or "なし")+"。",
            "この照合は予測固定後の診断に限定した。","","## 追加証拠による識別","",
            "|枝・文法|0問|1問|2問|","|---|---:|---:|---:|"]
    for t in TRACKS:
        for a in ARMS:
            counts=[str(out["anchors"][f"D32/{t}/{a}/{i}"][0]) for i in range(3)]
            lines.append("|"+t+"/"+a+"|"+"|".join(counts)+"|")
    lines+=["","候補群数は真理値ベクトルの異なる規則群の数を示す。0群と意見分裂はいずれも保留とし、理由を区別した。"]
    for name,title in [("primary","主条件"),("alternate","反実仮想")]:
        result=out["metrics"][name]
        lines+=["","## 未見入力への転移（"+title+"）","",
                "|条件|C|W|H|F|正答率|判断率|判断時精度|完了率|","|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
        def line(k,t):
            pct=lambda v:"算出不能" if v is None else f"{v:.1%}"
            return "|"+k+"|"+"|".join([str(t[x]) for x in "CWHF"]+
                   [pct(t[x]) for x in ("accuracy","coverage","precision","completion")])+"|"
        for k in conditions():lines.append(line(k,result["trials"][k]))
        for purpose,controls in result["constants"].items():
            for a,t in sorted(controls.items()):lines.append(line(purpose+" 常時 "+a,t))
        lines+=["","### 同一入力での変化","",
                "|比較|H→C|H→W|C→W|W→H|C→H|F関連|","|---|---:|---:|---:|---:|---:|---:|"]
        for k,r in result["changes"].items():
            lines.append("|"+k+"|"+"|".join(str(r["counts"][x]) for x in
                         ("H->C","H->W","C->W","W->H","C->H"))+"|"+str(len(r["failures"]))+"|")
    lines+=["","両条件の予測SHA-256は同一。試験の合格は正答数に依存しない。",
            "手設計の述語を用いた合成試験であり、自律的な概念発見、実際の専門家判断、実務への一般化は未検証。",""]
    return "\n".join(lines)


def main():
    # Inputs are file-specific, not directory grants. Only this process decodes S1/S2.
    mode=sys.argv[1]
    paths=[Path(x) for x in sys.argv[2:5]]
    pins=sys.argv[5:8]
    check(len(set(paths))==3 and len(pins)==3,"input count")
    names=dict(zip(paths,("source","labels","anchors")))
    accessed=[]
    def audit(event,args):
        if event.startswith(("socket.","subprocess.","os.system","sqlite3.","ctypes.","os.listdir","os.scandir")):
            raise PermissionError("forbidden operation")
        if event=="open":
            p=Path(args[0])
            check(p in names and args[1]=="r","unlisted file")
            accessed.append(names[p])
    sys.addaudithook(audit)
    raw=[p.read_bytes() for p in paths]
    check(all(sha256(x).hexdigest()==pin for x,pin in zip(raw,pins)),"input SHA mismatch")
    data=[parse(x) for x in raw]
    result=evaluate(*data,mode)
    check(accessed==["source","labels","anchors"],"access list")
    record=dict(result,reads=accessed,hashes=dict(zip(accessed,pins)))
    if mode=="official":record["report"]=render(result)
    return record


if __name__=="__main__":
    try:
        output=main()
    except Exception as exc:
        code=str(exc) if isinstance(exc,ValueError) and type(exc) is ValueError else type(exc).__name__
        output=dict(status="error",reason=code[:120])
    sys.stdout.buffer.write(canonical(output))
