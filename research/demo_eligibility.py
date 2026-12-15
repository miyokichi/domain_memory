"""Read-only B4 investigations. The reference lab and scoring files are not dependencies."""
import argparse
import json
from pathlib import Path
import sys

from eligibility import compare
from eligibility_evidence import join_b3
from semantic_proposal import require
from semantic_transfer import digest, freeze, run_transfer

ROOT = Path(__file__).resolve().parent
LAB = ROOT / "v03b_b4"
B3 = ROOT / "results/v03b/b3"
DATA = ROOT / "examples/v03b/b4"


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _history(definitions, domain, observations, initial, extra, probes):
    labels = list(initial)
    history = []
    for incoming in [None, *extra]:
        if incoming is not None:
            labels.append(incoming)
        result = compare(definitions, domain, observations, labels, probes)
        step = {k: result[k] for k in ("tables", "hypothesis_ids", "action", "first", "full_plan")}
        step["incoming"] = incoming["id"] if incoming else None
        if history and history[-1]["action"] == "candidate_only" and not result["tables"]:
            step["withdrawn"] = history[-1]["hypothesis_ids"]
        history.append(step)
    return history, result


def scenarios():
    # Standalone fixtures explicitly assume the scope and the supplied confirmations.
    # Never attach them to observations from the independent B3 experiment.
    definitions, domain, observations, initial, probes = [
        read(LAB / "inputs" / (key + ".json"))
        for key in ("definitions", "domain", "observations", "initial", "probes")]
    options = {p["id"]: p for p in probes}
    require(len(options) == len(probes), "duplicate probe ID")
    results = []
    for experiment in read(LAB / "experiments/scenarios.json"):
        available = [dict(options[k], cost=experiment["costs"].get(k, options[k]["cost"]))
                     for k in experiment["available"]]
        history, result = _history(definitions, domain, observations, initial, experiment["extra"], available)
        results.append(dict(case=experiment["case"], history=history, result=result))
    return results


def _b3():
    manifest = read(ROOT / "examples/v03b/b3/manifest.json")
    snapshot = read(B3 / "definitions" / (manifest["version"] + ".json"))
    saved_hash = snapshot.pop("sha256")
    frozen = freeze(snapshot)
    require(frozen.sha256 == saved_hash == manifest["definitions"], "B3 snapshot mismatch")
    require(snapshot == read(LAB / "inputs/definitions.json"), "different B4 fixture definitions")
    items = read(ROOT / "v03b_b3/inputs/transfer.json")
    links = read(ROOT / "v03b_b3/inputs/references.json")
    require(digest(items) == manifest["transfer"] and digest(links) == manifest["references"],
            "B3 source ledger mismatch")
    saved = join_b3(frozen, read(B3 / "fixed/predictions.json"), items["items"], links["links"])

    bridge = read(DATA / "bridge.json")
    records = read(DATA / "bridge_reviews.json")
    predictions = run_transfer(frozen, bridge["items"], bridge["links"],
                               lambda oid: lambda prompt: bridge["responses"][oid])
    joined = join_b3(frozen, predictions, bridge["items"], bridge["links"],
                     bridge["domain"], records, bridge["probes"])
    joined["domain"] = bridge["domain"]
    return saved, joined


def investigate():
    pairs = read(B3 / "confirmed.json")
    original = [{k: row[k] for k in ("case_id", "pair", "references", "missing", "next_action")}
                for row in pairs]
    saved, bridge = _b3()
    return dict(original_pairs=original, saved_b3=saved, synthetic_bridge=bridge,
                synthetic_domain=read(LAB / "inputs/domain.json"), scenarios=scenarios(),
                external_queries=0, messages_sent=0)


def markdown(report):
    saved, bridge = report["saved_b3"], report["synthetic_bridge"]
    cases = report["scenarios"]
    domain = report["synthetic_domain"]
    initial = cases[0]["result"]
    lines = ["# B4　使用資格の仮説と調査案", "", "## 証拠の区分", "",
             "3A由来の対には意味確認と適用範囲の裏付けが揃わず、条件推定を開始しなかった。", ""]
    for row in report["original_pairs"]:
        lines.append(f'- {row["case_id"]}（{", ".join(row["pair"])}）　{row["next_action"]}')
    lines.extend(["", f'B3固定応答は全軸既知が {len(saved["known"])} 観測'
                  f'（{", ".join(saved["known"])}）。比較対象は {len(saved["accepted"])} 観測。'
                  "意味の独立確認、適用範囲、集計母集団・範囲、使用可否の独立記録がない。", "",
                  "| 観測 | 保留理由 |", "|---|---|"])
    for key, reasons in saved["excluded"].items():
        lines.append(f'| {key} | {", ".join(reasons)} |')
    result = bridge["comparison"]
    lines.extend(["", f'別の合成結合試験ではB3を通した {len(bridge["accepted"])} 観測に対し、'
                  f'可否確認 {len(bridge["eligibility_reviews"])} 件、残存 {len(result["tables"])} 候補。'
                  f'次の確認先は {result["first"]}。', "",
                  "## 独立合成実験", "",
                  "この実験では配布資料の属性、集計条件、確認票を信頼済みの合成入力として扱う。"
                  "ビットは以下の状態順で、1は使用可、0は使用禁止。", ""])
    lines.extend(f'{i}. {" / ".join(state)}' for i, state in enumerate(domain["states"], 1))
    lines.extend(["", "| 試験 | 残数の推移 | 残存表 | 状態 | 第一候補 | 全識別費用 |",
                  "|---|---|---|---|---|---:|"])
    for sc in cases:
        r = sc["result"]
        steps = " → ".join(str(len(h["tables"])) for h in sc["history"])
        cost = r["full_plan"]["cost"] if r["full_plan"] else "—"
        lines.append(f'| {sc["case"]} | {steps} | {", ".join(r["tables"]) or "—"} | '
                     f'{r["action"]} | {r["first"] or "—"} | {cost} |')
    lines.extend(["", "## 初期条件での調査", "", "| 確認先 | 分離対 | 費用 | 分離対 / 費用 | 最大残数 |",
                  "|---|---:|---:|---:|---:|"])
    for p in initial["ranked"]:
        lines.append(f'| {p["id"]} | {p["separated"]}/{initial["total_pairs"]} | {p["cost"]} | '
                     f'{p["efficiency"]} | {p["worst"]} |')
    full = initial["full_plan"]
    lines.extend(["", f'次の1回の効率を優先すると {initial["first"]}。全識別の最小費用は '
                  f'{full["cost"]}（{", ".join(full["probes"])}、{full["individual_decisions"]} 判断）。'
                  "全二値関数、確定的な完全回答、加算可能な固定費用を仮定した。", ""])
    lines.extend(f"- {step}" for step in initial["investigation"])
    lines.extend(["", "### 資料で解決できない場合の質問案", ""])
    for p in initial["ranked"]:
        if p["id"] in [initial["first"], *full["probes"]]:
            lines.append(f'- {p["id"]}　{p["question"]}')
    lines.extend(["", "## 反例の検討", ""])
    for sc in cases:
        r = sc["result"]
        if r.get("conflicts"):
            withdrawn = [t for h in sc["history"] for t in h.get("withdrawn", {})]
            prefix = f'候補 {", ".join(withdrawn)} を撤回。' if withdrawn else ""
            lines.append(f'- {sc["case"]}　{prefix}{r["investigation"][0]}。')
    lines.extend(["", "規定検索・問い合わせは未実施。外部照会0回、質問送信0回。候補の公開・承認は行わない。",
                  "確認ID別の棄却理由、未確認の状態と回答別の残数は[分析JSON](investigation.json)を参照。", ""])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "results/v03b/b4")
    out = parser.parse_args().output
    report = investigate()
    scores = [dict(case=sc["case"], **{k: sc["result"][k] for k in ("action", "tables", "first")})
              for sc in report["scenarios"]]
    out.mkdir(parents=True, exist_ok=True)
    for name, data in (("investigation", report), ("predictions", scores)):
        (out / (name + ".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2,
                                                       allow_nan=False) + "\n", encoding="utf-8")
    summary = markdown(report)
    (out / "comparison.md").write_text(summary, encoding="utf-8")
    print(summary)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
