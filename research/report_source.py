"""Score sealed D1-D3 predictions after the isolated prediction worker has exited."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

from replay_handoff import read
from semantic_proposal import require
from semantic_transfer import digest
from source_reader import ROOT, SYNTHETIC

MODES = ("links_only", "literal", "fixed", "replay", "agent_scripted", "local_llm", "agent_local")


def score(out):
    manifest = read(out / "manifest.json")
    require(manifest["before"] == manifest["after"] == SYNTHETIC, "wrong workbook")
    for name, h in manifest["files"].items():
        require(Path(name).name == name and digest(read(out / name)) == h, "artifact hash mismatch")
    active = MODES if manifest["model"] else MODES[:-2]
    require(set(manifest["methods"]) == set(active), "unexpected method")
    scores = dict.fromkeys(MODES)
    for mode in active:
        path = out / (mode + ".json")
        data = read(path)
        require(digest(data) == manifest["methods"][mode]["predictions_sha256"]
                and data["mode"] == mode, "prediction hash mismatch")
        result = subprocess.run([sys.executable, "-B", "-X", "utf8",
                                 str(ROOT / "v03d_start/score.py"), str(path)],
                                capture_output=True, encoding="utf8")
        if not result.stdout:
            raise RuntimeError(result.stderr)
        report = json.loads(result.stdout)
        require(report["mode"] == mode and result.returncode == int(bool(report["errors"])),
                "unexpected scoring failure")
        scores[mode] = report
    return scores


def comparison(out, scores):
    manifest = read(out / "manifest.json")
    methods = manifest["methods"]
    d1 = scores["links_only"]["matched_total"]
    controls = manifest["agents"]
    lines = ["# Phase 3D　合成Excelの再調査", "",
             "対象は合成1冊の12測定です。同じ観測を各方式で再利用しました。独立した最終評価には使いません。",
             "", "## D1　資料取得", "",
             f"初期入力に個別注記は0件。照合後は一意な注記 {d1['linked'][0]}/8 件、"
             f"保留 {d1['hold'][0]}/4 件が出典・理由を含めて一致しました。"
             "同じ測定値や近接セルによる代用はありません。",
             "", f"読取前後のSHA-256はともに `{manifest['before']}` です。",
             "", "| 観測 | 実測セル | 照合結果 | 注記または次の調査 |",
             "|---|---|---|---|"]
    for evidence in read(out / "evidence.json"):
        row = evidence["row"]
        lines.append(f"| {row['id']} | {row['cell']} | {row['status']} | {row['note'] or evidence['next']} |")
    lines.extend(["", "## D2　固定定義による意味の再抽出", "",
                  "出典が正しい場合だけ属性に加点します。固定応答は手書きの接続試験用です。"
                  "既知の2属性を対象にした試験で、属性の発見や真の業務上の使用可否は未評価です。",
                  "", "| 方式 | 属性 | 両方一致 | 既知値 | 未登録値 | 不明 | 抽出呼出 | 処理失敗 |",
                  "|---|---:|---:|---:|---:|---:|---:|---:|"])
    for mode in MODES[1:]:
        if scores[mode] is None:
            lines.append(f"| {mode} | 未評価 | — | — | — | — | 0 | — |")
            continue
        g = scores[mode]["matched_total"]
        cells = ["/".join(map(str, g[key])) for key in
                 ("attributes", "complete_pairs", "known", "novel", "unknown")]
        method = methods[mode]
        lines.append("| " + " | ".join([mode, *cells, str(method["calls"]), str(method["failures"])]) + " |")
    lines += ["", "単語一致は中央部と中央値を未登録値として扱えず、表の上部と別試料の平均値を当該測定の属性と誤認しました。"
              "再生は保存応答の再検証です。エージェント経由の属性列は取得した根拠に同じ抽出器を適用した結果です。",
              "", "## D3　little_agent の調査経路", "",
              "実際の Agent.run に読取専用の read_measurement だけを登録しました。"
              "シート参照とセル位置はDomain Memoryで復元し、little_agentのExcel用共有文字列・セル読取り関数を利用しました。",
              ""]
    for mode, m in controls.items():
        lines += [f"- {mode}　直接照合と一致 {m['retrieved']}/12、回答の出典・保留一致 {m['cited']}/12。"
                  f"不足ありで読取り {m['reads']} 回、資料付き対照2件で不要な呼出 {m['unnecessary']} 回。"
                  f"全14件でツール要求 {m['calls']} 回、反復 {m['repeats']} 回、応答ステップ {m['steps']} 回、"
                  f"質問案 {m['proposals']} 件（集計不能 {m['unknown_questions']} 件）、送信0件、"
                  f"ツール失敗 {m['tool_errors']} 回、試行失敗 {m['failures']} 件。"]
    lines += ["", "ScriptedLLM が調査するかを指定しています。固定応答の成功は自律選択の成績に含めません。"]
    if manifest["model"] is None:
        lines.append("ローカルモデルの指定なし。実LLMの意味抽出と自律調査は未評価です。")
    else:
        lines.append(f"実モデルは {manifest['model']}。温度0、プロンプト {manifest['prompt_version']}。"
                     "呼出時間と処理失敗は実行記録に保存しています。")
    lines += ["", "## E　利用条件と限界", "",
              "独立した意味確認・規定の適用範囲・使用可否確認・現在有効な候補がなく、3Cへの引き渡しは0/12件です。"
              "次回は資料系列とロットを分け、予測を見ていない確認者に根拠を記録してもらう必要があります。",
              "", "[根拠](evidence.json)　[実行条件](manifest.json)　[ツール記録](agent_scripted.trace.json)　"
              "[採点](scores.json)　[処理失敗](failures.json)　[不足項目](requirements.json)"]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "results/v03d")
    out = parser.parse_args().output.resolve()
    require(out.is_relative_to(ROOT), "outside project")
    scores = score(out)
    with (out / "scores.json").open("x", encoding="utf8", newline="\n") as f:
        json.dump(scores, f, ensure_ascii=False, indent=2)
        f.write("\n")
    with (out / "comparison.md").open("x", encoding="utf8", newline="\n") as f:
        f.write(comparison(out, scores))
    print(out / "comparison.md")
