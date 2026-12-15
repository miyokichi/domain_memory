"""Offline B3 comparison. Run only after demo_semantics.py exits."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from v03b_b3 import score

ROOT = Path(__file__).resolve().parent
LAB = ROOT / "v03b_b3"


def measure(predictions, observations):
    """Keep failed calls in denominators, without pretending that they abstained."""
    gold = score.load(LAB / "scoring/expected.json")
    if predictions["version"] != gold["version"]:
        raise ValueError("version mismatch")
    expected = {k: v for k, v in score.index(gold).items() if k[0] in observations}
    got = score.index(predictions)
    errors = predictions.get("errors", [])
    failed = {e["obs"] for e in errors}
    if (len(failed) != len(errors) or not failed.issubset(observations)
            or len(observations) != len({k[0] for k in expected})
            or set(got) != {k for k in expected if k[0] not in failed}):
        raise ValueError("unexpected observation or missing result")
    if not errors and len(expected) == len(gold["rows"]):
        return dict(score.score(predictions), failed_calls=0)

    # The packaged scorer requires a complete matrix. Subsets and processing
    # failures use the same exact-match fields on the requested observations.
    metrics = {s: [0, 0] for s in ("known", "novel", "unknown")}
    failures, incorrect = [], set()
    unsupported = missed = 0
    for (obs, attribute), target in expected.items():
        state = target["status"]
        metrics[state][1] += 1
        if obs in failed:
            diff = ["processing_error"]
        else:
            row = got[obs, attribute]
            diff = [k for k in ("status", "value", "ref", "span") if row[k] != target[k]]
            if row["status"] == "unknown" and not (row.get("reason") or "").strip():
                diff.append("reason")
            if row["status"] != "unknown":
                span = row["span"]
                if not isinstance(span, list) or len(span) != 3 or any(type(v) != int for v in span[:2]):
                    diff.append("span_format")
            unsupported += int(state == "unknown" and row["status"] != "unknown")
            missed += int(state != "unknown" and row["status"] == "unknown")
        if diff:
            failures.append(dict(obs=obs, attribute=attribute, fields=diff))
            incorrect.add(obs)
        else:
            metrics[state][0] += 1
    return dict(fully_correct_attributes=[len(expected)-len(failures), len(expected)],
                fully_correct_observations=[len(observations)-len(incorrect), len(observations)],
                by_expected_state=metrics, assertions_on_unknown=unsupported, missed_evidence=missed,
                failed_calls=len(errors), failures=failures)


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def compare(out):
    ids = [item["obs"] for item in score.load(LAB / "inputs/transfer.json")["items"]]
    with TemporaryDirectory() as temp:
        path = Path(temp) / "baseline.json"
        subprocess.run([sys.executable, "-X", "utf8", str(LAB / "baseline.py"), str(path)], check=True)
        baseline = score.load(path)
    save(out / "baseline.json", baseline)
    reports = {"単語一致": measure(baseline, ids)}
    lines = ["# B3 合成資料での再抽出", "",
             "固定応答は手書きの契約例。単語一致と実モデルは全18観測を対象とする。"
             "各列は完全一致数 / 対象数。失敗した呼出しは分母に残し、保留に加点しない。", "",
             "| 方式 | known | novel | unknown | 属性 | 観測 | 誤断定 | 見逃し | 失敗観測 |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    details = []
    manifest = score.load(ROOT / "examples/v03b/b3/manifest.json")
    for mode, title in (("fixed", "固定応答"), ("local", "実LLM"), ("replay", "保存応答")):
        folder = out / mode
        if not folder.is_dir():
            continue
        predictions = score.load(folder / "predictions.json")
        responses = score.load(folder / "responses.json")
        if predictions["definition_sha256"] != manifest["definitions"] or responses["manifest"] != manifest:
            raise ValueError("incompatible snapshots")
        sample = responses["observations"]
        if mode == "local" and set(sample) != set(ids):
            raise ValueError("incomplete model sample")
        reports[title] = measure(predictions, sample)
        discovery = score.load(folder / "discovery.json")
        details.append(f'- {title}　提案 {len(discovery["proposals"])} 件、'
                       f'提案エラー {int("error" in discovery)} 件。意味の妥当性は未採点。')
    for name, result in reports.items():
        counts = [*result["by_expected_state"].values(), result["fully_correct_attributes"],
                  result["fully_correct_observations"]]
        cells = [f"{n}/{d}" if d else "評価不能" for n, d in counts]
        cells.extend(str(result[k]) for k in ("assertions_on_unknown", "missed_evidence", "failed_calls"))
        lines.append("| " + " | ".join([name, *cells]) + " |")
    if "実LLM" not in reports:
        details.append("- 実LLMは未評価。")
    lines.extend(["", "誤断定は保留すべき属性への値の付与。見逃しは明記された属性への保留。"
                  "状態、値、引用参照、原文範囲を照合した。", "",
                  f'固定定義 {manifest["version"]}（SHA-256 `{manifest["definitions"]}`）。'
                  "再抽出に提案応答は使っていない。", "", *details, "",
                  "失敗した観測・属性と不一致項目は[採点結果](scores.json)に記録。", ""])
    save(out / "scores.json", reports)
    report = "\n".join(lines)
    (out / "comparison.md").write_text(report, encoding="utf-8")
    return report


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "results/v03b/b3")
    print(compare(parser.parse_args().output))
