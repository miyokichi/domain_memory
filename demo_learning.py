"""Reproduce one synthetic learning cycle and evaluate the two frozen knowledge versions."""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import argparse
import json
import sys

from src.domain_memory.demo import run as bootstrap, suite
from src.domain_memory.evaluation import compare_cases
from src.domain_memory.learn import learn_header
from src.domain_memory.memory import Memory, digest, require
from src.domain_memory.server import read

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "examples" / "v02"


def train(path):
    """Only the training review and validation cases enter this stage."""
    review = read(DATA / "training" / "review.json")
    changes = read(DATA / "validation" / "suite_changes.json")
    validation = suite(True)
    layout = next(t for t in validation if t["name"] == "layout")
    layout.update(changes["layout"])
    validation.extend(changes["additional"])
    with closing(Memory(path)) as memory:
        bootstrap(memory)
        parent, old = memory.version()
        baseline = memory.check(layout["query"])
        require(baseline.get("diagnosis") == "unmapped_header", "expected an unmapped layout")
        finding, = memory.import_review(review)["ready"]
        edit = learn_header(memory, finding)
        draft = memory.propose(edit)["draft"]
        candidate = memory.review_binding(draft)
        memory.confirm_binding(draft, "simulation-verifier", candidate["candidate_hash"])
        report = memory.evaluate(draft, validation)
        require(report["passed"], f"validation failed: {report['errors']}")
        pending = memory.diagnose(layout["query"])
        require(memory.version() == (parent, old) and pending["result"] == baseline["result"],
                "premature publication")
        release = memory.approve(draft, validation, "simulation-publisher", accept_diff=report["diff_hash"])
        return dict(before=parent, after=release["version"], finding_id=finding,
                    training_hash=digest(review), validation_hash=digest(validation),
                    candidate=edit, confirmation="simulated", approval="simulated",
                    baseline=baseline["result"], pending=pending["result"],
                    validation_count=len(validation), validation_gains=report["gains"],
                    validation_regressions=report["regressions"],
                    changes=report["changed_expectations"],
                    validation_sources=sorted({c["source"] for t in validation for c in t["query"]["cells"]}))


def experiment():
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "learning.sqlite3"
        training = train(path)
        before, after = training["before"], training["after"]
        result = dict(training=training,
                      definitions={k: dict(name=v[0], formula=v[1]) for k, v in METRICS.items()})
        # The first read of the holdouts happens after publication and restart.
        with closing(Memory(path, readonly=True)) as memory:
            result["models"] = dict(before=memory.version(before)[1], after=memory.version(after)[1])
            seen = set(training["validation_sources"]) | {training["candidate"]["source"]}
            for group in ("final", "phase3"):
                cases = read(DATA / group / "cases.json")
                sources = {c["source"] for t in cases for c in t["query"]["cells"]}
                require(seen.isdisjoint(sources), "lot reused across datasets")
                seen.update(sources)
                result[group] = compare_cases(cases, memory.diagnose, before, after)
        return result


METRICS = {
    "accuracy": ("正答率", "根拠を含む正解件数 / 全件"),
    "evidence": ("根拠一致率", "規定・欄対応・採用セルが一致した件数 / 合否を期待する件数"),
    "transfer": ("知識転移率", "学習前の不正解から正解に変わった転移対象 / 転移対象の全件"),
    "resolution": ("保留解消率", "学習後に正しく合否を出せた件数 / 合否を期待し学習前は保留した件数"),
    "regression": ("退行率", "学習後に不正解になった件数 / 学習前に正解した件数（適切な保留を含む）"),
    "misapplication": ("誤適用率", "保留すべき案件での合否・誤った根拠や禁止候補の採用 / 全件"),
    "unnecessary_questions": ("不要な質問提案率", "質問を提案した件数 / 合否を期待する件数"),
    "appropriate_hold": ("適切な保留率", "保留原因・次の行動・根拠まで正しい件数 / 保留を期待する件数"),
}


def format_rate(rate):
    if rate["rate"] is None:
        return "評価不能（0/0）"
    return f'{rate["rate"]:.1%}（{rate["numerator"]}/{rate["denominator"]}）'


def outcome(score):
    if score["result"] == "UNKNOWN":
        return f'保留（{score["diagnosis"]}）'
    return f'{score["result"]}（{float(score["margin_nm"]):+g} nm）'


def markdown(report):
    t = report["training"]
    lines = [
        "# Domain Memory v0.2 学習前後の比較", "",
        f'合成データで知識版 v{t["before"]} と v{t["after"]} を比較した。'
        f'訂正は new.xlsx L2 評価!G8 の実測欄1件。確認と公開承認は模擬操作。', "",
        f'検証は {t["validation_count"]} 件合格。期待値を変えたのは '
        f'{len(t["changes"])} 件で、検証時の退行は {t["validation_regressions"]} 件。'
        '公開後にDBを再度開き、同一の最終評価入力と固定正解で両版を採点した。', "",
        f'検証用 L2 の判定は学習前が {t["baseline"]}、確認後の公開前が {t["pending"]}。'
        f'公開した v{t["after"]} では {t["changes"][0]["after"]["result"]} になった。', "",
        "## 最終評価", "",
        "| 指標 | 学習前 | 学習後・前後比較 | 分子 / 分母 |",
        "|---|---:|---:|---|",
    ]
    final = report["final"]
    for key, (title, definition) in METRICS.items():
        prior = final["before_metrics"].get(key)
        left = format_rate(prior) if prior else "前後比較"
        lines.append(f'| {title} | {left} | {format_rate(final["metrics"][key])} | {definition} |')
    lines.extend(["", "転移対象は新しい欄対応を必要とする H01、H02、H10。"
                  "合否の正解には余裕と根拠の一致も必要。分母が0件の率は評価不能とする。"])
    for group, name in (("final", "未見案件"), ("phase3", "Phase 3 の未解決事例（別集計）")):
        data = report[group]
        lines.extend(["", "## " + name, "", "| ID | 条件 | 正解 | 学習前 | 学習後 | 採用セル・規定版 | 分類 |",
                      "|---|---|---|---|---|---|---|"])
        for row in data["cases"]:
            after = row["after"]
            reference = "該当なし"
            if after["selected"]:
                cell = after["cell"]
                reference = f'{cell["source"]} {cell["location"]}・{after["rule"]["revision"]}'
            lines.append(f'| {row["id"]} | {row["name"]} | {row["expect"]["result"]} | '
                         f'{outcome(row["before"])} | {outcome(after)} | {reference} | {row["classification"]} |')
        lines.append("")
        for stage, title in (("before", "学習前"), ("after", "学習後")):
            counts = data[stage]
            failures = "、".join(counts["failures"]) or "なし"
            lines.append(f'- {title}の不正解 {len(counts["failures"])} 件（{failures}）。質問提案 {counts["proposals"]} 件、'
                         f'ユーザーへの実際の質問 {counts["actual_questions"]} 件。')
    lines.extend(["", "候補の使用可否と測定条件は採点用。Phase 3 の3件は同じ見出しが重複し、"
                  "現行の条件では測定位置や統計量を識別できない。", "",
                  "少数の合成事例による手続き上の未見評価であり、実案件での性能は未測定。"
                  "候補別の採否と根拠、知識版の全定義は [評価JSON](evaluation.json) に収録。", ""])
    return "\n".join(lines)


def write_results(report, directory):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "evaluation.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    (directory / "comparison.md").write_text(markdown(report), encoding="utf-8")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "results" / "v02")
    args = parser.parse_args()
    report = experiment()
    write_results(report, args.output)
    print(markdown(report))
    print(args.output.resolve())
