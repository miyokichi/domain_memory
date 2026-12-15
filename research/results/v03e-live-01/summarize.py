"""Generate the synthetic experiment report only from sealed results. No inference calls."""
import sys
from pathlib import Path
from statistics import median
sys.path.insert(0, str(Path(__file__).resolve().parent))
from grade import HERE, read, save, checksum
from live import MODEL


def load(file):
    return read(HERE / file)


def rate(pair):
    return "/".join(map(str,pair))


def row(name, score):
    totals = score["matched_total"]
    values = [rate(totals[k]) for k in ("attributes","complete_pairs","known","novel","unknown")]
    return "| " + " | ".join([name,*values,str(score["false_assertions"])]) + " |"


def report():
    e1 = load("e1.json")
    e2 = load("e2-scores.json")
    e3 = load("e3-metrics.json")
    agent = load("e3-scores.json")
    plan = load("e3-plan.json")
    counts = e3["counts"]
    text = [
        "# Phase 3E　合成Excelでの実モデル初回測定",
        "",
        "**調査の開始は12/12件、注記が一意な8件の最終回答は16/16属性が一致しました。** "
        "一方で保留理由を回答まで維持したのは2/4件です。資料を最初に渡した対照でも2/2件で再照会しました。"
        "直接抽出は3回ともJSONの形式違反が7件あり、厳密な採点は2/16属性でした。",
        "",
        f"試行 {HERE.name}。指定されたLAN内の推論サーバーで {MODEL} を温度0で実行。"
        "合成帳票1冊の開発用12観測のみを使用しました。実務資料、過去の会話、個人設定、認証情報は送っていません。",
        f"凍結定義 lab-D.1、SHA-256 `{plan['definition_sha256']}`。"
        f"原資料 SHA-256 `{plan['workbook_sha256']}`。",
        "",
        "## E1　接続とツール往復",
        "",
        f"モデル一覧と応答のIDは一致。短文応答 {e1['reply']}、模擬関数の返却値 {e1['returned']}。"
        "モデル一覧はHTTP 200。生成3リクエスト。ツール利用を明示した確認なので自律行動には含めません。[通信記録](e1.json)",
        "",
        "## E2　注記を直接渡した場合",
        "",
        "8注記を毎回独立に入力し、1注記につき2属性を照合しました。反復は同じ8件です。失敗した行も分母に含めました。"
        "根拠の参照先が一致し、語、状態、開始位置がすべて正しい場合に加点しました。",
        "",
        "| 方式 | 属性 | 両属性 | 既知 | 未登録 | 不明 | 誤断定数 |",
        "|---|---:|---:|---:|---:|---:|---:|",
        row("単語一致",e2["scores"]["literal"])]
    events = list(e1["events"])
    info = []
    for i in range(1,4):
        name = f"e2-{i}"
        s = e2["scores"][name]
        r = load(name+"-replay.scores.json")
        logs = load(name+".log.json")
        events.extend(logs["events"])
        text.append(row(f"実生成 {i}回目",s))
        text.append(row(f"囲み除去後の再生 {i}回目",r))
        converted = load(name+"-replay.log.json")["converted"]
        info.append(f"- [{i}回目]({name}.log.json)　{len(logs['events'])}回生成、中央値 {s['median_seconds']:.2f} 秒。"
                    f"処理失敗 {len(s['failed'])} 件、引用不一致 {s['citation_errors']} 件、"
                    f"既知属性の退行 {s['known_regressions']}/12。囲みを除いた応答 {len(converted)} 件。")
    text += ["", *info, "", "厳密な予測が試行間で変化した観測は " + ("、".join(e2["varied"]) or "なし") + "。"
             "誤断定数は有効な属性出力で誤った値を断定した数です。処理失敗は別集計です。",
             "3回ともM27以外の7件はJSONをMarkdownのコードブロックで囲んでいました。処理失敗により既知属性11件を喪失し、"
             "未登録の2件も取り込めませんでした。厳密な出力での誤断定0件は、大部分が未処理である点に注意が必要です。",
             "", "### 形式違反の例　M25", "",
             "原文「断面の中央部で測定し、最小値を記録した。」に対し、「中央部」の引用は「断面の中央部で測定し」、"
             "「最小値」の引用は「最小値を記録した」でした。両方とも原文に含まれます。"
             "先頭のコードフェンスでJSON読込みが失敗し、初回の処理は引用検証へ進めませんでした。",
             "", "以下は[初回の応答](e2-1.log.json)です。", "", "~~~~text",
             load("e2-1.log.json")["responses"][4]["response"], "~~~~", "",
             "初回の保存応答を含め、コードブロックの外枠だけを除く再生では新しい推論も語の修正も行いません。"
             "単語一致は中央部、中央値を見落とし、印刷位置と別試料の記述を当該測定に誤適用しました。"
             "[厳密採点と不一致](e2-scores.json)　[初回再生](e2-1-replay.scores.json)",
             "", "## E3　little_agent の自律調査", "",
             "実際の Agent.run で各観測を新規実行しました。初期入力は測定参照と値・単位、固定定義です。"
             "資料付き対照2件だけは該当行と出典も与えました。利用可能な関数は read_measurement だけで、選択は auto です。"
             "元のシステム文や履歴は転送せず、合成試験用の文面と当該試行内のツール往復だけをモデルに渡しました。",
             "", f"- 調査開始 {counts['started']}/12、正しい対象指定 {counts['targeted']}/12。",
             f"- 取得前の個別注記は0件。取得後の原文・参照一致 {counts['quotes_obtained']}/8、保留理由の一致 {counts['hold_obtained']}/4。",
             f"- 最終回答の原文・参照一致 {counts['quotes_final']}/8、保留理由の一致 {counts['hold_final']}/4。",
             f"- 資料付き対照での不要な照会 {counts['controls_requeried']}/2、計 {counts['control_calls']} 回。対照の回答で出典一致 {counts['controls_cited']}/2。",
             f"- 14試行で生成 {counts['model_calls']} 回、ツール要求 {counts['tool_requests']} 回、反復 {counts['repeats']} 回。"
             f"質問案 {counts['questions']} 件、集計不能 {counts['questions_unknown']} 件、実送信0件。",
             f"- 実行・回答形式の失敗 {counts['failures']} 件。不足ありで2回目以降の要求 {counts['extra_requests']} 回。"
             f"全体で対象外の指定 {counts['wrong_targets']} 回、返却されたトレース上のツール失敗 {counts['tool_errors']} 件。"
             f"所要時間中央値は不足あり {counts['median_seconds']:.2f} 秒、対照 {counts['median_control_seconds']:.2f} 秒、全体 {counts['median_all_seconds']:.2f} 秒。",
             "", "### 取得後に回答が成立しなかった事例", "",
             "- [M30](e3-10.json) は初回で not_found を取得後、注記台帳!A1 を指定して再照会しました。"
             "専用ツールは元の実測セル以外を拒否します。実験アダプターが初回の証拠と2回目のエラー出力を照合して停止したため、"
             "Agent.run の最終トレースは返りませんでした。要求2回、実読取り1回。異なる引数のため同一要求の反復には数えません。"
             "モデルが拒否後に立て直せたかは未評価です。",
             "- [M31](e3-11.json) は conflict を取得後、HTTP 200で本文が空の回答を返しました。"
             "本文のJSONを読めず、適切な保留として加点していません。",
             "", "### エージェント自身が最終回答で返した属性", ""
             "| 方式 | 属性 | 両属性 | 既知 | 未登録 | 不明 | 誤断定数 |",
             "|---|---:|---:|---:|---:|---:|---:|",
             row("実生成",agent),row("囲み除去後の再生",load("e3-replay.scores.json")),
             "", "別モデルによる再抽出はしていません。取得記録と回答の出典を照合し、B3の引用検証を行ってから独立採点しました。",
             "M27は「表の上部」を印刷位置と読み、断面の部位を不明としました。"
             "M28は「別試料の平均値」を除外し、対象の統計量を不明としました。両観測で確認の質問を提案しました。",
             "E2は3Dの直接抽出プロンプトを維持し、E3は最終回答でMarkdownを使わないよう明記しています。"
             "与えた情報と出力形式も異なるため、両者の得点差をツール利用の効果だけに帰属できません。",
             "[調査記録と指標](e3-metrics.json)　[初期条件](e3-plan.json)　[回答の採点](e3-scores.json)",
             "", "| 観測 | 条件 | 照会数 | 取得一致 | 回答の出典・状態一致 | 所要秒 | 記録 |",
             "|---|---|---:|---|---|---:|---|"]
    for d,(file,h) in zip(e3["details"],load("e3-index.json")):
        assert checksum(HERE/file)==h
        events.extend(load(file)["events"])
        status = "対照" if d["control"] else "不足あり"
        got = "提供済み" if d["control"] else "一致" if d["acquired"] else "未取得"
        text.append(f"| {d['id']} | {status} | {d['attempts']} | {got} | {'一致' if d['citation_ok'] else '不一致'} | {d['seconds']:.2f} | [開く]({file}) |")
    text += ["","### 保留と質問案","","| 観測 | 台帳の状態 | 回答の状態 | 質問案の数 |",
             "|---|---|---|---:|"]
    for d,(file,h) in zip(e3["details"],load("e3-index.json")):
        if d["control"] or (d["linked"] and not d["questions"]):
            continue
        run = load(file)
        source = (run.get("retrieved") or {}).get("status","未取得")
        status = (run.get("answer") or {}).get("status","未処理")
        n = len(d["questions"]) if d["questions"] is not None else "集計不能"
        text.append(f"| {d['id']} | {source} | {status} | {n} |")
    assert all(e.get("served_model")==MODEL for e in events)
    assert load("wire-check.json")["total"] == len(events)
    text += ["", "## 次に確認すべき点", "",
             "1. 直接抽出の出力形式を固定し、引用検証の前にJSONとして読める割合を測ります。",
             "2. 対象外の照会が拒否された場合、初回の根拠と拒否結果を分けて保持し、保留へ戻れるかを別試行で確認します。",
             "3. 取得済み資料と再照会の条件を明文化し、根拠の鮮度が同じ場合と違う場合で調査行動を比較します。",
             "", "## 評価の境界", "",
             f"合計 {len(events)} 回の推論応答で指定モデルIDを確認。"
             "合成入力と当該セッションの関数呼出からリクエスト本文のSHA-256を再構築し、送信直前の記録と照合しました。"
             "[本文照合](wire-check.json)。固定応答、模擬サーバー、再生は実生成の集計に含めていません。"
             "初回の出力を保持し、最良試行の選択や失敗の除外は行っていません。"
             "単一書式の合成例であり一般化性能は未評価です。独立した意味・使用可否の確認と規定の適用証拠がないため、3Cへの引き渡しは0件です。"
             "既存設定、DB、MCP、承認、公開には変更を加えていません。",
             "", "Phase 3Dの固定応答は過去の接続試験であり、今回の実験では未使用です。"
             "別PCでの予備評価も行っていません。開発PCの実行経路から許可されたLAN推論先だけに接続しました。"]
    with (HERE/"comparison.md").open("x",encoding="utf8",newline="\n") as f:
        f.write("\n".join(text)+"\n")


if __name__ == "__main__":
    report()
