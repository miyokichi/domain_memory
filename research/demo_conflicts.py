"""Read-only replay and reporting for the Phase 3A synthetic investigations."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys
import unicodedata

from conflict_analysis import analyze, KINDS
from memory import SCOPE, diagnosis_report, digest, header_issue, number

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "examples" / "v03a"
SCOPE_FIELDS = (SCOPE + " report layout").split()
CELL_FIELDS = "source revision location header value unit".split()


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def snapshot_diagnose(models):
    def diagnose(query, version):
        if str(version) not in models:
            raise ValueError("unknown version")
        return diagnosis_report(models[str(version)], query, version)
    return diagnose


def project_query(query):
    """Copy only fields in the v0.2 query schema, excluding scoring metadata."""
    result = {key: query.get(key) for key in [*SCOPE_FIELDS, "date"]}
    result["cells"] = [{key: cell.get(key) for key in CELL_FIELDS} for cell in query.get("cells", [])]
    return result


def _normalize(header):
    text = unicodedata.normalize("NFKC", header)
    return " / ".join(" ".join(part.split()) for part in text.split("/"))


def _observation(request, query, raw, row, trace):
    scope = {key: query[key] for key in SCOPE_FIELDS}
    cell = row["cell"]
    reference = {key: cell[key] for key in ("source", "revision", "location")}
    purpose = request.get("purpose")
    rule = trace.get("rule")
    rule_ref = None
    if rule and rule.get("finding_id") and rule.get("revision"):
        rule_ref = dict(id=rule["finding_id"], revision=rule["revision"])
    binding = row.get("binding")
    header = cell["header"] if isinstance(cell["header"], str) else ""
    role = header_issue(header) or (binding or {}).get("role")
    missing = [k for k, v in {**scope, **reference, "purpose": purpose, "date": query["date"]}.items()
               if not isinstance(v, str) or not v.strip()]
    if trace.get("version") is None:
        missing.append("model_version")
    if not rule_ref:
        missing.append("rule_ref")
    if not header.strip() or role not in ("design", "target", "limit", "measured"):
        missing.append("header")
    try:
        number(cell["value"], cell["unit"])
    except ValueError as error:
        missing.append("unit" if str(error) == "unit" else "value")
    identity = [reference, scope, purpose, rule_ref, request.get("model_version")]
    normalized = _normalize(header)
    return dict(id=raw.get("id") or digest(identity), reference=reference, cell=cell,
                source_context=raw.get("source_context"), purpose=purpose, scope=scope,
                date=query["date"], model_version=request.get("model_version"), rule_ref=rule_ref,
                rule=rule, binding=binding, role=role, header=normalized,
                parent_header=normalized.rpartition(" / ")[0] or None,
                diagnosis=trace.get("diagnosis"), result=trace.get("result"),
                selected=row["reason"] == "selected", selection_reason=row["reason"],
                missing=sorted(set(missing)))


def replay(requests, diagnose):
    observations = []
    for request in requests:
        query = project_query(request["query"])
        version = request.get("model_version")
        try:
            if type(version) is not int:
                raise ValueError("unknown version")
            trace = diagnose(query, version)
            if trace.get("version") != version:
                raise ValueError("unknown version")
        except ValueError as error:
            if str(error) != "unknown version":
                raise
            trace = dict(diagnosis="unknown_version",
                         candidates=[dict(cell=c, reason="unknown_version") for c in query["cells"]])
        for raw, row in zip(request["query"].get("cells", []), trace["candidates"], strict=True):
            observations.append(_observation(request, query, raw, row, trace))
    return observations


def known_regressions(cases, diagnose):
    results = []
    for case in cases:
        request = dict(purpose="via_diameter_lower_bound", model_version=4,
                       query=project_query(case["query"]))
        observations = replay([request], diagnose)
        report = analyze(observations, {})
        results.append(dict(id=case["id"], context_available=any(
            obs["source_context"] for obs in observations), **report))
    return results


def score_pairs(cases, gold):
    if {case["id"] for case in cases} != set(gold):
        raise ValueError("different cases in analysis and gold")
    expected = {(key, *sorted(pair)) for key, labels in gold.items() for pair in labels["pairs"]}
    actual = {(case["id"], *sorted(row["pair"])) for case in cases
              for row in case["findings"] if row["kind"] == "candidate_for_refinement"}
    detected = len(expected & actual)
    mismatches = []
    for case in cases:
        labels = gold[case["id"]]
        expected_kinds = [labels["kind"], *labels.get("additional_kinds", [])]
        actual_kinds = [row["kind"] for row in case["findings"]]
        if sorted(expected_kinds) != sorted(actual_kinds):
            mismatches.append(case["id"])
    return dict(expected=len(expected), detected=detected, false_positives=len(actual - expected),
                classification_mismatches=sorted(mismatches),
                missed=len(expected - actual), unexpected_pairs=sorted(actual - expected),
                missed_pairs=sorted(expected - actual),
                precision=detected / len(actual) if actual else None,
                recall=detected / len(expected) if expected else None)


def summarize(cases):
    counts = Counter(row["kind"] for case in cases for row in case["findings"])
    return dict(counts={k: counts[k] for k in KINDS},
                needs_confirmation=counts["insufficient_evidence"] + counts["evidence_conflict"],
                cases=cases)


def experiment():
    models = load(DATA / "models.json")
    diagnose = snapshot_diagnose(models)
    requests = load(DATA / "observations.json")
    observations = {case["id"]: replay(case["requests"], diagnose) for case in requests}
    if len(observations) != len(requests):
        raise ValueError("duplicate investigation ID")
    result = dict(model_digest=digest(models))
    for name in ("diagnosis_only", "confirmed"):
        records = {} if name == "diagnosis_only" else load(DATA / "confirmations.json")
        result[name] = summarize([dict(id=key, **analyze(items, records))
                                  for key, items in sorted(observations.items())])
    result["known_regressions"] = summarize(known_regressions(
        load(ROOT / "examples/v02/phase3/cases.json"), diagnose))
    # The independent labels first become visible after both analyses are complete.
    gold = load(DATA / "gold.json")
    for name in ("diagnosis_only", "confirmed"):
        result[name]["score"] = score_pairs(result[name]["cases"], gold)
    return result


def percent(value):
    return "評価不能" if value is None else f"{value:.1%}"


def markdown(report):
    lines = ["# Phase 3A　確認済みの使用可否の比較", "",
             "知識版 v4 で独立した合成12組を再診断した。同じ組の中で比較し、"
             "同一観測の確認が矛盾した場合は他の対から隔離した。", ""]
    for name, title in (("diagnosis_only", "診断のみ"), ("confirmed", "確認記録を追加")):
        section = report[name]
        score = section["score"]
        lines.extend([f"## {title}", "", "| 分類 | 件数 |", "|---|---:|"])
        lines.extend(f"| {key} | {count} |" for key, count in section["counts"].items())
        lines.extend(["", f'期待 {score["expected"]} 対、検出 {score["detected"]} 対、'
                      f'誤検出 {score["false_positives"]} 対、見逃し {score["missed"]} 対。'
                      f'適合率 {percent(score["precision"])}、再現率 {percent(score["recall"])}。', "",
                      f'追加確認は {section["needs_confirmation"]} 件（情報不足と根拠の矛盾）。'
                      f'正解と分類の内訳が異なる組は {len(score["classification_mismatches"])} 組。', ""])
    lines.extend(["両条件で同じ正解対を使用。診断だけでは可否が未確認のため、候補を出さず保留する。"
                  "分類は比較した対と隔離した観測をそれぞれ1件と数える。", "",
                  "## 確認後の内訳", "", "| 組 | 観測 | 分類 | 理由 | 根拠ID | 次の行動 |",
                  "|---|---|---|---|---|---|"])
    for case in report["confirmed"]["cases"]:
        for row in case["findings"]:
            lines.append(f'| {case["id"]} | {", ".join(row["observation_ids"])} | {row["kind"]} | '
                         f'{row["reason"]} | {", ".join(row["evidence_ids"]) or "なし"} | {row["next_action"]} |')
    lines.extend(["", "## 既知の難問の再診断", "",
                  "採点欄は入力から除外した。独立した可否の確認記録は0件。", "",
                  "| 案件 | 元の判定 | 診断 | 追加確認する対 | 測定位置・統計量の手掛かり |",
                  "|---|---|---|---:|---|"])
    for case in report["known_regressions"]["cases"]:
        obs = case["observations"][0]
        context = "あり" if case["context_available"] else "入力から復元不能"
        lines.append(f'| {case["id"]} | {obs["result"]} | {obs["diagnosis"]} | '
                     f'{len(case["findings"])} | {context} |')
    lines.extend(["", "## Phase 3Bへの引き継ぎ", "",
                  "各候補について、先に原資料の注記と規定を照合する。解決しない場合の質問案を以下に示す。", ""])
    for case in report["confirmed"]["cases"]:
        for row in case["findings"]:
            if row["kind"] == "candidate_for_refinement":
                lines.append(f'- {case["id"]}　{row["question_if_unresolved"]}')
    lines.extend(["", "原資料の参照、入力時点の役割、引用、比較対象は[分析JSON](conflicts.json)に収録した。"
                  "合成事例の検出率は実案件での精度を示すものではない。", ""])
    return "\n".join(lines)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "results" / "v03a")
    args = parser.parse_args()
    report = experiment()
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "conflicts.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    summary = markdown(report)
    (args.output / "conflicts.md").write_text(summary, encoding="utf-8")
    print(summary)
