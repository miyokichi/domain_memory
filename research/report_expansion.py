"""Offline only. Produce human inspection tables from a sealed and graded 3F.3 run."""
from pathlib import Path
from hashlib import sha256
import json

ROOT = Path(__file__).resolve().parent
LIVE = ROOT/"results/v03f3/live01"


def read(p):
    return json.loads(p.read_bytes())


def joined(items):
    return "、".join(items) or "—"


def ratio(x):
    return "評価不能" if x is None else f"{x[0]}/{x[1]}"


def table(lines, columns, rows):
    lines.extend(["","| "+" | ".join(columns)+" |","|"+"---|"*len(columns)])
    for row in rows:
        cells = [str(c).replace("|","&#124;").replace("\n","<br>") for c in row]
        lines.append("| "+" | ".join(cells)+" |")
    lines.append("")


def render(folder=LIVE):
    seals = read(folder/"checksums.json")
    for k,h in seals.items():
        if sha256((folder/k).read_bytes()).hexdigest()!=h:
            raise ValueError("changed experiment")
    def get(k):
        return read(folder/(k+".json"))
    score,meta,prop = get("scores"),get("manifest"),get("proposals")
    bundle,citations = get("bundle"),get("citations")
    lines = ["# Phase 3F.3 合成試験の実測記録","","## 実行条件","",
             f"モデル {get('config')['model']}、温度0。モデル照会1回、推論{meta['inference_count']}回。"
             f"開始から予測固定まで{meta['elapsed']:.2f}秒。再試行なし。"
             "採点前に本体の出力を固定し、保存応答をオフライン再生した。"
             "判定対象は合成記録欄への記載可否に限る。","","## 生成原文と反証例","",
             "原応答は [response-01.json](response-01.json) に保存。"
             "規則と反証例の意味は自動認証していない。"]
    if prop["raw"] is not None:
        from discovery_trial import decode
        raw = decode(get("response-01")["response"]["body"])["hypotheses"]
        for i,r in enumerate(raw):
            if isinstance(r,dict) and all(isinstance(r.get(k),str) for k in ("id","rule","falsifier")):
                label = "形式不適合・隔離" if i in prop["invalid"] else "形式有効"
                lines.extend(["",f"### `{r['id']}` （{label}）","",r["rule"],"","**反証例**","",r["falsifier"]])
            else:
                lines.extend(["","~~~json",json.dumps(r,ensure_ascii=False),"~~~"])
    if score is None:
        lines.extend(["","提案または行列エラーのため、比較成績は評価不能。"])
    else:
        fit,mem = get("qualification"),get("memory")
        lines.extend(["","## 予測の固定と識別可能性","",
                      f"生成{prop['raw']}件、形式有効{len(prop['rules'])}件、"
                      f"初期4件と整合{len(fit['start'])}件、異なる予測ベクトル{fit['distinct']}種。"
                      f"初期unsureありは {joined(fit['uncertain'])}。",
                      f"ID単位の順位は {joined(fit['primary']['ranked'])}。"
                      f"同じベクトルをまとめた順位は {joined(fit['collapsed']['ranked'])}。",
                      "","○ は include、× は exclude、？ は unsure、— は転移対象外。"])
        labels = dict(include="○",exclude="×",unsure="？")
        for key in ("old","new"):
            m = bundle[key]
            if m:
                qs = list(next(iter(m.values())))
                table(lines,["候補",*qs],([h,*[labels[row[q]] for q in qs]] for h,row in m.items()))
        lines.extend(["## 目的別の確認と転移","",
                      "質問の括弧内は識別できる仮説対数。unsure は支持に含めず、反対票だけを除外した。"
                      "同じ18観測を各目的で再利用している。"])
        rows,steps = [],[]
        for w,r in score["results"].items():
            state = mem["branches"][w]["snapshot"]
            for i,item in enumerate(r["log"]):
                q=item["q"]
                steps.append([w,f"{q} ({state['history'][i]['pairs'][q]})",
                              item["answer"],joined(item["remaining"])])
            steps.append([w,state["stop"],"終了",joined(r["remaining"])])
            for k in ("before","after"):
                s=r[k]
                rows.append([w,k,ratio(s["exact"]),ratio(s["decided"]),ratio(s["decision_hits"]),
                             ratio(s["decision_precision"]),len(s["held"]),
                             s["decided"][0]-s["decision_hits"][0],joined(s["unsupported"])])
        table(lines,["目的","質問 / 停止理由","回答","残存"],steps)
        table(lines,["目的","確認","完全一致","断定","判断正答","判断精度","保留","判断可能で誤断定","根拠不足で断定"],rows)
        table(lines,["目的","新カード","正解事実で再計算","改善","退行"],
              ([w,ratio(r["card_only"]),ratio(r["oracle_facts"]["exact"]),joined(r["improved"]),
                joined(r["regressed"])] for w,r in score["results"].items()))
        lines.extend(["完全一致は状態・引用集合・記載判断が一致した数。正しい保留を含む。"
                      "判断可能13件を分母とする断定・判断正答と、断定した中での判断精度を区別した。"
                      "正解事実への差し替えは採点時のみ。","","## 観測別の判定根拠","",
                      "括弧内は確認後の候補ごとの票。保留には情報不足・候補ゼロ・票の混在・未確定票を含む。"])
        outputs = get("outputs")
        def cell(w,k):
            q = outputs["keys"][k]
            after = outputs["after"][w][k]
            if q is None:
                return after
            m = bundle["new"] if q in next(iter(bundle["new"].values()),{}) else bundle["old"]
            votes = joined([h+labels[m[h][q]] for h in score["results"][w]["remaining"]])
            return f"{after} ({votes})"
        table(lines,["ID","対応","確認前",*score["results"]],
              ([k,outputs["keys"][k] or "—",outputs["before"][k],
                *[cell(w,k) for w in score["results"]]] for k in citations))
        lines.extend([f"事実一致 {ratio(score['facts'])}。不一致 {joined(score['fact_failures'])}。"
                      f"処理エラー {joined(score['errors'])}。"])
    lines.extend(["","## 逐語引用と抽出理由","",
                  "位置は0始まり、終端を含まない。理由はモデル応答または検証エラーの記録。"])
    rows=[]
    for k,c in citations.items():
        f=bundle["facts"][k]
        rows.append([k,c["note"]["text"],f["status"],joined([f"{v} [{i},{j})" for i,j,v in c["spans"]]),f["reason"] or "—"])
    table(lines,["ID","原文","状態","引用","理由"],rows)
    return "\n".join(lines)


if __name__=="__main__":
    report=render()
    with (LIVE/"tables.md").open("x",encoding="utf8") as f:
        f.write(report)
