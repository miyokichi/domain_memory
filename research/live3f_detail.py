"""Post-score diagnostics. Do not use in a prediction process."""
from collections import Counter
from discovery_trial import decode, text
from live3f_audit import verify
from demo_discovery import ARMS, KIT, checksum, read, records, require, save
from live3f_wire import OUT


def details():
    s = read(OUT/"scores.json")
    audit = verify()
    require(s["manifest_sha256"]==audit["manifest_sha256"],"unverified scores")
    gold = read(KIT/"scoring/key.json")
    sources = {r["obs"]:r for r in records("transfer")}
    pairs = {(p["obs"],p["axis"]):p for p in s["pairs"]}
    rows = []
    reasons = {k:Counter() for k in ARMS}
    for ev in audit["events"][1:]:
        i,arm,obs = ev["session"],ev["arm"],ev["obs"]
        data = read(OUT/f"response-{i:02}.json")
        rejected = data["result"].get("error")
        if rejected:
            reasons[arm][rejected]+=1
        try:
            original = decode(data["response"]["body"])["rows"]
        except (ValueError,KeyError,TypeError):
            original = []
        ids = s["scores"][arm]["alignment"]
        for axis,target in enumerate(gold["targets"][obs]):
            expected = "unknown" if target is None else ("known" if target in gold["vocab"][axis] else "novel")
            keys = ids.get(str(axis),[])
            attr = keys[0] if len(keys)==1 else None
            raw = [r for r in original if isinstance(r,dict) and r.get("attribute")==attr]
            raw = raw[0] if len(raw)==1 else None
            row = next((r for r in data["result"]["rows"] if r["attribute"]==attr),None)
            p = pairs[obs,axis]
            rows.append(dict(session=i,arm=arm,obs=obs,source=sources[obs],axis=axis,attribute=attr,
                             expected=expected,target=target,raw=raw,final=row,
                             empty_reason=raw is not None and not text(raw.get("reason")),
                             batch_rejection=rejected,official_failure=p[arm+"_error"],change=p["change"]))
    return dict(scores_sha256=checksum(OUT/"scores.json"),rejected_responses=reasons,rows=rows)


def table(data):
    lines = ["# 転移実験の全件明細", "",
             "正解欄は予測の確定と独立採点を終えた後に照合しました。原回答欄の値は未検証の記録です。"
             "判定欄は既存の検証と配布採点器による結果で、応答全体の棄却時は全属性がエラーです。",
             "", "各観測で1行目が brief、2行目が full になるよう属性ごとに並べています。"]
    for record in records("transfer"):
        lines += ["", "## "+record["obs"]+"　"+record["ref"],"",record["text"],"",
                  "|属性|条件|正解|原回答|理由|検証後|採点|",
                  "|---|---|---|---|---|---|---|"]
        for row in sorted((r for r in data["rows"] if r["obs"]==record["obs"]),key=lambda r:(r["axis"],r["arm"])):
            raw = row["raw"] or {}
            final = row["final"] or {}
            link = f"[{row['arm']}](response-{row['session']:02}.json)"
            cols = [row["attribute"],link,row["expected"]+" "+(row["target"] or ""),
                    str(raw.get("status","—"))+" "+str(raw.get("value") or ""),
                    raw.get("reason") or "空欄",final.get("status","未対応"),
                    row["official_failure"] or "一致"]
            lines.append("|"+"|".join(str(v).replace("|","／").replace("\n"," ") for v in cols)+"|")
    return "\n".join(lines)+"\n"


if __name__=="__main__":
    d = details()
    save(OUT/"details.json",d)
    with (OUT/"observations.md").open("x",encoding="utf8",newline="\n") as f:
        f.write(table(d))
    print(d["rejected_responses"])
