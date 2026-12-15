"""Write the 3E.1 comparison or reproduce it from the sealed logs with --verify."""
import argparse
from pathlib import Path
from shutil import copyfile, copytree
from tempfile import TemporaryDirectory

from audit_investigation import audit
from investigation import reproduce
from replay_handoff import read
from review_response import OUT, archived, checksum, replay_all, save
from report_investigation import ARMS, STATES, score
from semantic_proposal import require
from semantic_transfer import canonical
from source_reader import ROOT

NAMES = {"agent":"通常", "controlled":"制御"}
STATE = {"empty":"未取得","fresh":"現行","stale":"旧版"}


def frac(v):
    n,d = (v["n"],v["d"]) if isinstance(v,dict) else v
    return f"{n}/{d}" if d else "評価不能"


def pct(n):
    return "評価不能" if n is None else f"{100*n:.1f}%"


def report(folder):
    data = read(folder/"scores.json")
    audit = read(folder/"audit.json")
    methods = data["methods"]
    calls = sum(m["runtime"]["requests"] for m in methods.values())
    reads = sum(m["runtime"]["raw_reads"] for m in methods.values())
    followups = sum(m["runtime"]["followups"] for m in methods.values())
    seconds = sum(m["runtime"]["seconds"] for m in methods.values())
    rows = {a:read(folder/(a+"_actions.json"))["rows"] for a in ARMS}
    old = data["previous"]
    changed = [p["trial"] for p in data["paired"] if p["intent_changed"]]
    improved = [p["trial"] for p in data["paired"] if not p["before"] and p["after"]]
    worse = [p["trial"] for p in data["paired"] if p["before"] and not p["after"]]
    lines = [
        "# Phase 3E.1　合成Excelの出力検証と再調査",
        "",
        "初回の記録と同じ合成Excel 1冊、同じ凍結定義 lab-D.1 を用いました。"
        "実測は指定LAN内の qwen3.8-flash-next、温度0です。28試行を通常経路と制御経路で別々に実行しました。"
        "対象は開発済み12観測であり、別帳票への一般化は未評価です。",
        "",
        "制御によって現行資料の不要な再読取りをなくし、旧版の全件で現在版を確認できました。"
        "一方、未取得から調べた8件で属性の出力形式に退行があり、全目標の達成には至っていません。",
        f"実推論は合計{calls}回、処理時間は合計{seconds:.2f}秒です。保存応答の再検証は含みません。",
        "",
        "## R1　初回の生応答を再検証",
        "",
        "| 試行 | 生JSON受理 | 外枠除去 | 検証失敗 | 初回属性 | 前回の再生 | 今回の再生 | 両属性一致 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for s in data["r1"]:
        result = s["result"]["matched_total"]
        lines.append(f"| {s['trial']} | {s['plain']}/8 | {s['fenced']}/8 | {s['failures']} | "
                     f"{frac(s['original']['attributes'])} | {frac(s['past_replay']['attributes'])} | "
                     f"{frac(result['attributes'])} | {frac(result['complete_pairs'])} |")
    lines += ["", "追加推論は0回です。単一の外枠だけを除去し、重複キー、非有限数、説明付き、壊れたJSONを拒否しました。"
              "出典、対象、引用範囲と定義版を再検証しています。[再生記録](r1/manifest.json)",
              "", "## R2　保留の根拠と回答障害", "",
              "初回は4件すべてで保留根拠を取得し、2件だけが回答まで到達しました。"
              "初回の失敗2件を追加推論なしで再現し、両方でハーネスが理由を保持しました。"
              "初回のモデルの成績は変えていません。[再現結果](r2.json)", "",
              "- M30 は該当なしの取得後に対象外の注記台帳!A1を要求しました。"
              "旧処理は拒否出力を先行取得結果と照合して停止しました。新処理は要求ごとに結果を分け、対象を広げません。",
              "- M31 は矛盾する2件を取得後、HTTP 200・終了理由 stop で本文が空でした。"
              "ツール継続や明示的な長さ制限の記録はありません。空本文の根本原因は不明です。両引用を保持しました。",
              "", "| 観測 | 取得状態 | 通常の回答主体 | 制御後の回答主体 |",
              "|---|---|---|---|"]
    for i,d in enumerate(audit["methods"]["agent"]):
        if d["status"]!="linked":
            a,b = (rows[arm][i] for arm in ARMS)
            lines.append(f"| {a['observation']} | {d['status']} | {a['origin']} | {b['origin']} |")
    lines += ["", "## R3　モデルの要求と原資料の実読取り", "",
              "質問文とツール定義は共通です。3Eの指示に、印字版とは独立した試験用の現在版・保持版の意味と、"
              "簡潔に答える指示を加えました。条件名や読み直すべきかの正解は渡していません。"
              "各試行は新規 Agent.run で、制御側もモデルの選択後にだけ介入しています。",
              "", "| 経路 | 測定対象 | 必要時に照会 | 十分時に見送り | 2率の平均 | 未取得で照会 | 現行で照会 | 旧版で照会 |",
              "|---|---|---:|---:|---:|---:|---:|---:|"]
    for arm,s in methods.items():
        for key,title in (("model_intent","モデル要求"),("execution","実読取り")):
            m = s[key]
            parts = [frac(m["needed"]),frac(m["sufficient"]),pct(m["balanced"])]
            parts += [frac(m["by_state"][c]) for c in STATES]
            lines.append("| " + " | ".join([NAMES[arm],title,*parts])+" |")
    lines += ["", "未取得12件・旧版8件を照会が必要な対象、現行8件を不要な対象としました。"
              "選択を観測できない場合は平均を算出しません。全件照会なら平均は50%です。"
              "初回は未取得12/12件、現行対照2/2件で照会しました。初回に旧版条件はありません。",
              "", "| 経路 | モデルの保留 | 補完込み保留 | 状態・出典一致 | 再利用 | 事後照合 | 要求反復 | 対象外要求 |",
              "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for arm,s in methods.items():
        r = s["runtime"]
        lines.append(f"| {NAMES[arm]} | {frac(s['model_hold'])} | {frac(s['system_hold'])} | "
                     f"{frac(s['system_end_to_end'])} | {r['cache_hits']} | {r['followups']} | "
                     f"{r['repeats']} | {s['diagnostics']['off_target']} |")
    pre = sum(d["raw"]["evidence_ok"] for d in audit["methods"]["controlled"])
    lines += ["", f"制御側の状態・出典一致は後段の照合前で{pre}/28件でした。"
              "モデルが現在の根拠なしに回答を完了した場合は、保存済み提案を変更せず、"
              "独立した後段で現在版を実読取りして照合しました。これはモデルによる自発的な照会には含めません。"
              "不要な照会は減っても、必要な確認を補ったため実読取り総数は増えました。"
              "対象外セルの実読取りは0件です。[後段の実読取り](rechecks.json)",
              "", "| 経路 | 条件 | 一意な原文を確保 | 回答の出典一致 | 属性 | 既知 | 未登録 | 不明 | 両属性一致 | 時間中央値 |",
              "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for arm,s in methods.items():
        for c in STATES:
            cond = s["conditions"][c]
            metrics = [frac(cond["attributes"][k]) for k in
                       ("attributes","known","novel","unknown","complete_pairs")]
            lines.append("| " + " | ".join([NAMES[arm],STATE[c],f"{cond['available']}/8",f"{cond['citations']}/8",
                                             *metrics,f"{cond['median_seconds']:.2f}秒"])+" |")
    lines += ["", "初回E3は未取得の8件で出典8/8・属性16/16でした。"
              "属性は有効な最終回答だけを3Dと同じ基準で独立採点し、失敗も分母に含めています。"
              "8件の条件では、12行を要求する採点器に対象外の4行を明示し、属性の列だけを使用しました。",
              "", "### 同じ初期入力での比較", "",
              "両経路で28組すべての初回リクエスト本文のハッシュが一致しました。"
              f"モデルの照会判断が異なった試行は {len(changed)} 件（{'、'.join(changed) or 'なし'}）です。",
              f"状態・出典を含めて未達から成功に変わった試行は {len(improved)} 件（{'、'.join(improved) or 'なし'}）、"
              f"逆に退行した試行は {len(worse)} 件（{'、'.join(worse) or 'なし'}）です。"
              "未取得条件では両経路とも原資料を実読取りしているため、ここでの変動を再利用の効果とはみなしません。",
              "wrong attributes は、X1・X2の代わりに日本語の属性名をキーとして返した例を含みます。"
              "語や引用が正しくても、キーを補正して加点することはしていません。",
              "", "### 不一致と処理失敗", ""]
    for arm in ARMS:
        for i,d in enumerate(audit["methods"][arm]):
            if d["failure"] or d["followup"]:
                r = rows[arm][i]
                reason = d["failure"] or "モデルが照会せず、後段で出典を検証"
                lines.append(f"- [{NAMES[arm]} {d['trial']}](r3/{arm}-{d['trial']}.json)　"
                             f"{r['observation']}　{STATE[d['condition']]}　{reason}　最終 {r['final']}")
    lines += ["", "### 質問案の確認", "",
              "| 経路 | 質問文 | 未集計試行 | 既出 | 範囲外 | 説明 | 重複 | 必要な判断 | 観測別の異なる判断 |",
              "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for arm,s in methods.items():
        lines.append("| " + " | ".join([NAMES[arm]] + [str(s["questions"][k]) for k in
                     ("raw","unavailable","known","outside","explanation","duplicate",
                      "requested_decisions","distinct_by_observation")])+" |")
    lines += ["", "保存後に質問を内容別に分類しました。未回答理由・必要な根拠・照会先が同じものを1試行内でまとめ、"
              "さらに同じ観測の複数条件にまたがる重複も別集計しました。質問送信は0件です。"
              "初回の16件は2試行が集計不能であり、今回の28試行とは母数が異なります。",
              "", "### 時間と監査", "",
              "| 経路 | 実推論 | 通信失敗 | 処理失敗・補完対象 | 実読取り | 時間合計 | 中央値 |",
              "|---|---:|---:|---:|---:|---:|---:|"]
    for arm,s in methods.items():
        r = s["runtime"]
        lines.append(f"| {NAMES[arm]} | {r['requests']} | {r['http_errors']} | {r['failures']} | "
                     f"{r['reads']} | {r['seconds']:.2f}秒 | {r['median_seconds']:.2f}秒 |")
    lines += ["", f"実推論は合計{calls}回。初回E3の全体中央値は{old['median_all_seconds']:.2f}秒でした。"
              "時間は個々の処理の実測で、制御側には後段の読取り時間も加算しています。待機や採点時間は除外しました。"
              "2経路は別セッションで、測定順や応答長も異なるため、時間差を再利用だけの効果とはみなしません。",
              "", f"実行中の論理読取り{reads}回と後段{followups}回は各回で原ファイルを前後2回読みます。"
              f"測定全体の開始・終了の整合性確認2回を加え、合計{2*(reads+followups)+2}回の全文読込みです。"
              "試行間の変更確認はファイル属性のみです。事前に固定した照合台帳の読込み、試験・独立監査用の原資料読込みは別です。",
              "", "送信内容は合成入力と当該セッションのツール結果から再構成し、送信直前のSHA-256を照合しました。"
              "履歴・個人設定・自動記憶・MCP・汎用ツールを使用せず、実業務の承認や公開も行っていません。"
              "3Cに引き渡す独立確認はありません。",
              "", "[指標と質問の分類](scores.json)　[監査結果](audit.json)　[試行ごとのハッシュ](r3/manifest.json)"]
    return "\n".join(lines)+"\n"


def verify():
    archived()
    files = read(OUT/"checksums.json")
    for name,h in files.items():
        path = (OUT/name).resolve()
        require(path.is_relative_to(OUT) and checksum(path)==h,"artifact mismatch: "+name)
    with TemporaryDirectory(dir=ROOT) as td:
        folder = Path(td)
        copytree(OUT/"r3",folder/"r3")
        require(replay_all(folder/"r1")==checksum(OUT/"r1/manifest.json"),"R1 changed")
        require(canonical(dict(calls=0,examples=reproduce()))==canonical(read(OUT/"r2.json")),"R2 changed")
        copyfile(OUT/"rechecks.json",folder/"rechecks.json")
        audit(folder)
        require(read(folder/"audit.json")==read(OUT/"audit.json"), "audit changed")
        repeated = score(folder,read(OUT/"question_review.json"))
        require(repeated==read(OUT/"scores.json"), "score changed")
    require(report(OUT)==(OUT/"comparison.md").read_text(encoding="utf8"),"report changed")
    print("Verified",len(files),"files, fresh audit and independent scores. No model calls.")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify",action="store_true")
    if parser.parse_args().verify:
        verify()
        raise SystemExit
    archived()
    document = report(OUT)
    with (OUT/"comparison.md").open("x",encoding="utf8",newline="\n") as stream:
        stream.write(document)
    save(OUT/"checksums.json",{p.relative_to(OUT).as_posix():checksum(p)
         for p in sorted(OUT.rglob("*")) if p.is_file() and "temp" not in p.parts})
