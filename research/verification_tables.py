"""Render sealed 3G scores and the re-investigation queue, offline."""
from report_verification import OUT, METHODS, read, checksum, require, save

STATUS = dict(hypothesis_gap="候補不足",multiple="複数",hidden_counterexample="単一・反例あり",
              matches_four="単一・4問整合",uncertain="未確定")
CHANGES = ("correct_to_wrong","hold_to_wrong","correct_to_hold","wrong_to_hold",
           "wrong_to_correct","hold_to_correct")


def render(result,folder):
    require(result["manifest_sha256"]==checksum(folder/"manifest.json"),"different run")
    lines = ["# 3G 条件別の比較","",
             "条件名は方式 / 上限 / 目的。正・誤・保は正答、誤断定、保留を表す。"
             "質問の内訳は識別・単一等への反証・初期全員一致の検査の順。"
             "全表で同じ資料を再使用した。"]
    def table(title,columns,rows):
        lines.extend(["","## "+title,"","| "+" | ".join(columns)+" |","|"+"---|"*len(columns)])
        for row in rows:
            lines.append("| "+" | ".join(map(str,row))+" |")
    def pct(x):
        return "評価不能" if x is None else f"{100*x:.1f}%"
    def counts(row,keys):
        return " / ".join(str(row[k]) for k in keys)
    def cells(r):
        return counts(r,("correct","wrong","hold"))
    def triple(xs):
        return " / ".join(f"{x:.3g}" for x in xs)
    queue = {}
    for path,title in (("archive","保存実測の再解析"),("synthetic","合成規定による並行評価")):
        rows = result[path]
        if rows is None:
            lines.append("保存結果の不一致により集計停止。")
            continue
        raw = read(folder/(path+".json"))
        def describe(k,r):
            trail = raw[k]["log"]
            qs = " → ".join(e["q"]+("○" if e["answer"]=="include" else "×") for e in trail)
            if r["status"]=="hypothesis_gap":
                queue[path+"/"+k] = dict(reason="hypothesis_gap",snapshot=raw[k]["head"],
                    scope=raw[k]["scope"],reviews=raw[k]["events"],rejected=raw[k]["rejected"],
                    can_decide=False,can_publish=False)
            return [k,qs or "—",r["asked"],counts(r["kinds"],("split","challenge","shared")),
                    ",".join(r["remaining"]) or "—",STATUS[r["status"]],
                    ",".join(r["unchecked"]) or "—",cells(r["transfer"])]
        table(title+"　照会順と8カード",["条件","照会（○可、×不可）","問数","内訳","残存","事後検査",
              "残存全員一致・未確認","正 / 誤 / 保"],[describe(k,r) for k,r in rows.items()])
        if path=="archive":
            table(title+"　18観測",["条件","判断可能13件の正 / 誤 / 保","処理失敗","判断率",
                  "判断精度","完全一致 / 18","根拠不足5件の誤断定","必要な保留"],
                  [[k,cells(r),len(r["error_ids"]),pct(r["decision_rate"]),pct(r["precision"]),
                    r["exact"],len(r["unsupported"]),len(r["necessary_holds"])] for k,r in rows.items()])
        else:
            table(title+"　20件",["条件","正しい数値","誤った数値","適切な保留","過剰な保留","誤判定ID","過剰な保留ID"],
                  [[k,*[r["numeric"][field] for field in ("correct_numeric","false_numeric","correct_hold","missed_numeric")],
                    ",".join(r["groups"]["false_numeric"]) or "—",",".join(r["groups"]["missed_numeric"]) or "—"]
                   for k,r in rows.items()])
        change = "changes" if path=="archive" else "labels_changes"
        table(title+"　変化した件数",["条件","対照","正→誤","保→誤","正→保","誤→保","誤→正","保→正","保→誤のID"],
              [[k,label,*[len(r[change][base][t]) for t in CHANGES],
                ",".join(r[change][base]["hold_to_wrong"]) or "—"]
               for k,r in rows.items() for base,label in (("initial","照会前"),("split2","split/2"))])
    table("回答16通り　既定順",["方式 / 上限","不足検出 / 13","反例見逃し単一","未解決複数",
          "正しい単一 / 3","誤った候補ゼロ","総問数","内訳"],
          [[k,*[result["stress"][k][x] for x in ("gap_detected","false_single","missed_unresolved",
              "matched_single","false_gap","asked")],counts(result["stress"][k],("split","challenge","shared"))]
           for k in METHODS])
    table("24優先順の最小 / 平均 / 最大",["条件","不足検出 / 13","反例見逃し単一","正しい単一 / 3",
          "L7不足検出","M4不足検出","N9不足検出","総問数"],
          [[k,*[triple(result["sensitivity"][k][x]) for x in
            ("gap_detected","false_single","matched_single","gap_L7","gap_M4","gap_N9","asked")]]
           for k in METHODS])
    return "\n".join(lines)+"\n",queue


if __name__=="__main__":
    report,queue = render(read(OUT/"scores.json"),OUT)
    with (OUT/"tables.md").open("x",encoding="utf8") as f:
        f.write(report)
    save(OUT/"reinvestigate.json",queue)
