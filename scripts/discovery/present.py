"""Public Japanese summaries. Only this code reports the result of a model run."""
from .common import encode
from .verify import cite

REASONS = {
    "missing_input": "値が足りません",
    "unknown_input": "未定義の項目があります",
    "out_of_scope": "適用範囲外の値です",
    "withdrawn_evidence": "採用版の根拠が撤回されました",
    "open_question": "利用者への確認が残っています",
    "disputed_case": "同じ入力について指摘を確認中です",
    "unconfirmed_mapping": "入力値を引用内で確認できません",
    "confirm_header_unit": "見出しの単位と入力単位の対応を確認してください",
    "model_error": "モデルを実行できませんでした",
    "stale_version": "採用版が異なります",
    "stale_base": "更新元の版が異なります",
    "no_adopted_model": "採用済みモデルがありません",
    "stale_candidate": "候補の提出後に状況が変わりました。現在の資料で再検証してください",
    "unknown_event": "指定の記録がありません",
    "quote_not_found": "引用と原文が一致しません",
    "missing_origins": "入力に対応する引用がありません",
    "unresolved_questions": "未回答の質問があります",
    "unresolved_issues": "未解決の指摘があります",
    "failed_checks": "検査に失敗した候補は採用できません",
    "previous_case_error": "旧版で処理した入力の再試算で実行エラーがありました",
    "review_token_mismatch": "確認した候補と一致しません",
    "unsupported_file": "対応していないファイル形式です",
    "utf8_required": "テキストを UTF-8 で保存してください",
    "context_too_large": "資料が送信上限を超えています。新しい業務を作るか対象を絞ってください",
}


def failure(report):
    if report.get("failures"):
        return "\n".join(f"{f['id']}　期待 {encode(f['expected'])}　実行 {encode(f['actual'])}"
                         for f in report["failures"][:10])
    code = report.get("error", "")
    return (REASONS.get(code, code) + "　" + str(report.get("detail", ""))).strip()


def model_lines(model):
    lines = [model["purpose"], "適用範囲　" + model["scope"]]
    for key, label in (("inputs", "案件"), ("items", "明細")):
        for field in model.get(key, []):
            options = [field["type"]]
            if "unit" in field:
                options.append(field["unit"])
            if field.get("optional"):
                options.append("任意")
            for attr in ("min", "max", "choices"):
                if attr in field:
                    options.append(attr + "=" + encode(field[attr]))
            lines.append(f"・{label} {field['name']}　{field['meaning']}（{'、'.join(options)}）")
    for rule in model["rules"]:
        lines.append(rule["id"] + "　" + rule["claim"])
    return lines


def show_state(state):
    lines = [f"資料・発言 {len(state['sources'])}件　質問 {len(state['questions'])}件　指摘 {len(state['issues'])}件"]
    for source in state["sources"][-12:]:
        lines.append(f"{source['id']}　{source['title']}　{source['text'][:64].replace(chr(10), ' ')}")
    active = state["active"]
    if active:
        lines.append("採用版 " + active["id"] + ("（根拠撤回により停止中）" if active.get("withdrawn") else ""))
        lines.extend(model_lines(active["model"]))
    else:
        lines.append("未採用です。資料を追加するか、仕事内容をチャットに書いてください。")
    if state.get("pending"):
        draft = state["pending"]
        status = "検査通過" if draft["checked"] else "未合格"
        lines.append(f"未採用の候補 {draft['id']}（{status}）　/review で確認できます。")
    for item in state["questions"] + state["issues"]:
        lines.append(f"{item['id']}　{item['question']}")
    return "\n".join(lines)


def summary(action, data):
    if "error" in data:
        return "処理を保留しました。\n" + failure(data)
    if action == "ask_user":
        return "\n".join([f"確認したい点　{data['id']}", data["question"], "",
                          "判断が分かれる例", data["witness"], "",
                          "読み取った内容", *["・" + s for s in data["concepts"]],
                          *[f"仮説 {n}　{h}" for n, h in enumerate(data["hypotheses"], 1)]])
    if action == "report_error":
        return f"指摘 {data['id']} を {data['run']} に記録しました。同じ条件での計算を保留します。\n{data['question']}"
    if action == "propose_model":
        checks = data["checks"]
        if not checks["passed"]:
            return f"候補 {data['id']} は検査に失敗しました。採用版は変更していません。\n" + failure(checks)
        repair = (f"元の案 {data['repair_of']} で行の定義が全試験と不一致だったため、"
                  "列を明細に対応付けて再検査しました。\n") if data.get("repair_of") else ""
        return (repair + f"候補 {data['id']} の検査を通過しました。まだ採用していません。\n"
                f"新規 {checks['new']}件、旧版 {checks['replayed']}件（変更 {len(checks['replaced'])}件）、"
                f"必須入力の欠損 {len(checks['missing_checked'])}件。\n"
                "「候補を確認」または /review で根拠と試験内容を確認してください。")
    if action == "run_table":
        lines = [f"表の試算 {data['id']}　採用版 {data['binding']['version']}　{len(data['runs'])}件",
                 "列の対応　" + encode(data["binding"]), "適用範囲　" + data["scope"]]
        for run in data["runs"]:
            out = run["output"]
            why = out.get("reason", "")
            value = (str(out["result"]) + "　" + out["basis"] if out["result"] is not None else
                     ("実行失敗 " if run["status"] == "error" else "保留 ") +
                     REASONS.get(why, why) + " " + out.get("field", ""))
            lines.append(f"{run['key']}　行 {encode(run['rows'])}　{run['id']}　{value}")
        for rule in data["rules"]:
            refs = "、".join(ref["source"] for ref in rule["citations"])
            lines.append(f"{rule['id']}　{rule['claim']}　根拠 {refs}")
        lines.append("列の意味と単位を確認してください。個別の入力と引用は /history u番号 で表示できます。")
        return "\n".join(lines)
    if action == "run_case":
        out = data["output"]
        lines = [f"実行 {data['id']}　採用版 {data['version']}　" +
                 ("手入力試算" if data["mapping"] == "manual" else "引用付き試算")]
        lines.append(data["purpose"])
        if out["result"] is not None:
            lines.append("結果　" + str(out["result"]))
        else:
            why = out["reason"]
            lines.append(("実行失敗　" if data["status"] == "error" else "保留　")
                         + REASONS.get(why, why) + "　" + out.get("field", ""))
        lines.extend(("適用範囲　" + data["scope"], "入力　" + encode(data["inputs"])))
        extra = {k: v for k, v in out.items() if k not in ("result", "basis", "field", "reason")}
        if extra:
            lines.append("詳細　" + encode(extra))
        for origin in data["origins"]:
            lines.append(f"{origin['field']}　{origin['source']} {origin['line']}行「{origin['quote']}」")
        for rule in data["rules"]:
            lines.append(f"{rule['id']}　{rule['claim']}")
            for ref in rule["citations"]:
                lines.append(f"  {ref['source']} {ref['title']} {ref['line']}行「{ref['quote']}」")
        lines.append("項目の意味、単位と入力の対応をご確認ください。")
        return "\n".join(lines)
    return "案内（未検証）\n" + data["message"]


def review_text(review, state):
    version, arg, report = review["version"], review["arguments"], review["report"]
    lines = [f"候補 {version}　変更元 {arg.get('base', '不明')}"]
    if review.get("repair_of"):
        lines.append(f"元の案 {review['repair_of']} で全試験が明細行を使っていました。"
                     "入力定義を明細に移し、元の SELECT の job が明細を読むように補っています。"
                     "業務がこの単位で扱えるか確認してください。")
    if report.get("impact"):
        impact = report["impact"]
        lines.append(f"旧版の異なる入力を直近 {impact['checked']}件再試算。"
                     f"変更 {len(impact['changes'])}件、上限のため未確認 {impact['omitted']}件。")
        kinds = {"changed": "結果変更", "detail": "根拠・詳細変更", "now_held": "新たに保留",
                 "now_decisive": "保留を解除", "error": "処理失敗"}
        for change in impact["changes"]:
            marker = "指摘済み" if change["reported"] else "影響を確認"
            lines.append(f"{change['run']}　{marker}（{kinds[change['kind']]}）"
                         f"{encode(change['before'])} → {encode(change['after'])}")
    if not report["passed"]:
        return "\n".join([*lines, "検査失敗", failure(report)])
    lines.extend([arg["reason"], *model_lines(arg["model"]), "", "規則ごとの根拠"])
    for rule in arg["model"]["rules"]:
        for ref in rule["citations"]:
            doc = next((d for d in state["sources"] if d["id"] == ref["source"]), None)
            place = "撤回済み"
            if doc:
                position = cite(state, ref)
                place = f"{doc['title']} {position['line']}行" + ("" if position["unique"] else "（同文複数）")
                if doc["kind"] == "relay":
                    place += "（中継、原本の確認が必要）"
            lines.append(f"{rule['id']}　{ref['source']} {place}「{ref['quote']}」")
    lines.append("\n期待値と一致した例")
    for test in report["tests"]:
        lines.append(f"{test['id']}　{encode(test['input'])} → {encode(test['expect'])}")
    for change in arg.get("changes", []):
        before = report["replaced"][change["id"]]
        lines.append(f"旧例変更 {change['id']}　旧 {encode(before)}　{change['why']}　"
                     f"{change['source']}「{change['quote']}」")
    for ref in arg["answers"] + arg.get("resolutions", []):
        lines.append(f"解決 {ref.get('question', ref.get('issue'))}　{ref['source']}「{ref['quote']}」")
        if "test" in ref:
            lines.append(f"　入力を補足した確認例　{ref['test']}")
    lines.append("\n実行する SQL\n" + arg["model"]["sql"])
    if review["current"]:
        lines.extend(["\n引用が規則を裏付けるか、意味・単位・適用範囲・例外・権限を確認してください。",
                      "有限例の検査です。この業務の手元の試算にのみ採用します。",
                      f"/adopt {version} {review['token']}"])
    else:
        lines.append("現在の採用対象ではありません。")
    return "\n".join(lines)
