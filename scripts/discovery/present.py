"""Public Japanese summaries. Only this code reports the result of a model run."""
from .common import encode
from .grounding import confirmation_requests, review_notes
from .impact import difference
from .verify import cite

REASONS = {
    "invalid_draft": "項目案の形式を確認してください",
    "no_sources": "先に手順書、業務の説明または担当者の回答を追加してください",
    "first_draft_only": "項目からの作成は初版専用です。改訂には通常のチャットを使ってください",
    "stale_outline": "資料または質問が変わりました。項目案を見直してください",
    "use_full_learning": "この資料と質問には通常のチャットか /learn を使ってください",
    "need_answer": "手元に /note で担当者の回答を追加してください。複数の質問は通常のチャットで確認してください",
    "wrong_result_type": "結果の種類を確認してください。整数、数値、文字の指定と一致する必要があります",
    "duplicate_field_label": "項目名が重複しています。意味が異なる場合は区別できる名前を指定してください",
    "need_detail_example": "集計を検査するため、2行以上の明細を含む検査例が必要です",
    "insufficient_items": "明細が必要な行数に達していません",
    "invalid_min_items": "明細付きの業務で必要行数を0～200の整数で指定してください",
    "unchanged_sql": "計算式が変更されていません。根拠と期待値を再確認してください",
    "no_proposal": "まだ比較する候補がありません",
    "already_asked": "同じ内容の質問が残っています",
    "indistinguishable_hypotheses": "答えが変わる具体例がありません",
    "contradicts_observation": "既知の例と合わない仮説を見直してください",
    "witness_test_required": "質問で示した入力を回答後のテストに追加してください",
    "excluded_concept": "別の意味と確認済みの列です",
    "wrong_concept": "ほかの項目の見出しです",
    "concept_change_requires_evidence": "概念の変更には新たな根拠が必要です",
    "missing_input": "値が足りません",
    "unknown_input": "未定義の項目があります",
    "ungrounded_choice": "引用元の資料にない区分があります。実際の名称と判断条件を確認してください",
    "out_of_scope": "適用範囲外の値です",
    "withdrawn_evidence": "採用版の根拠が撤回されました",
    "open_question": "利用者への確認が残っています",
    "disputed_case": "この案件の指摘を確認中です",
    "superseded_input": "訂正前の入力です。訂正済みの案件を確認してください",
    "pending_revision": "追加された規定・文書の影響を確認中です",
    "unaddressed_revision": "改訂の疑いがある資料を根拠に含め、適用範囲を確認してください",
    "unknown_revision": "指定された資料に未確認の改訂はありません",
    "invalid_revision_scope": "対象条件または適用期間と採用版の入力定義を照合してください",
    "revision_examples_required": "変更の対象になる例でも検査してください",
    "outside_revision_scope": "指定した改訂範囲外でも試算結果が変わります。/impact で対象を確認してください",
    "different_case": "指摘と別の案件です",
    "invalid_case_id": "案件番号を確認してください。前後の空白は使えません",
    "case_id_not_in_source": "指定の案件番号が原文で見つかりません",
    "unlinked_correction": "案件番号がないため、訂正元の指摘番号を指定して再提出してください",
    "need_new_sourced_case": "訂正後の原文を付け、同じ案件の入力を再提出してください",
    "correction_still_held": "ほかの保留理由があります。訂正は未確定です",
    "independent_example_required": "利用者が用意した別の例で、結果が出るケースを検査してください",
    "independent_mismatch": "手元の正解に合わない例が残っています",
    "full_table_required": "有効な入力が限られているため、全組合せに手元の正解を入力してください",
    "already_a_test": "候補の試験と同じ入力です。別の例を選んでください",
    "already_checked": "この入力には手元の正解が登録済みです",
    "unconfirmed_binding": "手元で確認済みの列対応が必要です",
    "wrong_table_selection": "指定した表・見出し行・採用版に対する列の対応だけを提案できます",
    "stale_mapping": "確認待ちの列対応がないか、別の候補に変わりました",
    "obsolete_binding": "以前の列対応は無効です。新しい対応を確認してください",
    "no_table": "「資料を追加」で表を登録してください",
    "reload_header": "資料と見出し行を確認し「読み直す」を押してください",
    "invalid_header_row": "見出し行は1～256の整数です",
    "empty_mapping": "業務の入力に使う列を選択してください",
    "changed_headers": "見出しか表の前提が変わりました。列対応を再確認してください",
    "unconfirmed_mapping": "入力値を引用内で確認できません",
    "confirm_header_unit": "見出しの単位と入力単位の対応を確認してください",
    "model_error": "モデルを実行できませんでした",
    "stale_version": "採用版が異なります",
    "stale_base": "更新元の版が異なります",
    "ambiguous_sql_edit": "変更前の文字列は現行SQLの中に一箇所だけある範囲を正確に指定してください",
    "not_a_failed_test": "現在の候補で不一致の試験を指定してください",
    "inherited_test": "採用版から引き継いだ試験は、新しい根拠に基づく規則の変更が必要です",
    "unchanged_test": "保留以外の試験に、元の値と異なる正解を指定してください",
    "no_adopted_model": "採用済みモデルがありません",
    "stale_candidate": "候補の提出後に状況が変わりました。現在の資料で再検証してください",
    "unknown_event": "指定の記録がありません",
    "already_reported": "その案件には確認中の指摘があります",
    "invalid_issue_category": "指摘の種類は unknown、input、exception、revision、interpretation から選んでください",
    "no_result_to_dispute": "今の採用版で指摘できる試算がありません。案件を確認してください",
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
    if "result_type" in model:
        lines.append("結果の種類　" + {"integer": "整数", "number": "数値", "text": "文字"}[model["result_type"]])
    if model.get("min_items"):
        lines.append(f"明細は{model['min_items']}行以上必要です。足りない場合は保留します。")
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
    for concept in model.get("concepts", []):
        refs = "、".join(r["source"] for r in concept["citations"])
        lines.append(f"・{concept['field']}　{concept['relation']}　根拠 {refs}")
        if concept.get("aliases"):
            lines.append("　同じ意味　" + "、".join(concept["aliases"]))
        if concept.get("distinct"):
            lines.append("　区別する項目　" + "、".join(concept["distinct"]))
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
    for item in state.get("revisions", []):
        lines.append(f"改訂を確認　{item['source']}　{item['reason']}　対象 {encode(item['scope']) if item['scope'] else '全件'}")
    if state.get("mapping"):
        lines.append(f"列の対応を確認　/mapping {state['mapping']['id']}")
    return "\n".join(lines)


def show_model(state):
    active = state["active"]
    if not active:
        return "採用版がありません。資料を追加して学習を依頼してください。"
    model = active["model"]
    lines = ["手元の試算に使う業務モデル　" + active["id"], *model_lines(model)]
    if active.get("withdrawn"):
        lines.insert(1, "根拠撤回により停止中　" + "、".join(active["withdrawn"]))
    lines.append("\n規則と出典")
    sources = {s["id"]: s for s in state["sources"]}
    for rule in model["rules"]:
        for ref in rule["citations"]:
            if ref["source"] in sources:
                pos = cite(state, ref)
                lines.append(f"{rule['id']}　{ref['source']} {pos['title']} {pos['line']}行「{ref['quote']}」")
    lines.append(f"回帰試験 {len(active['tests'])}件")
    for change in state.get("revisions", []):
        lines.append(f"改訂を確認中　{change['source']}　{change['reason']}　{encode(change['scope'])}")
    for item in state["questions"] + state["issues"]:
        lines.append(f"{item['id']}　{item['question']}")
    return "\n".join(lines)


def _edits(changes, *, sql=False):
    groups = {"inputs": "項目", "items": "明細", "rules": "規則", "concepts": "概念",
              "scope": "対象範囲", "purpose": "目的", "sql": "計算式", "min_items": "必要な明細行数",
              "result_type": "結果の種類"}
    def describe(value):
        if value is None:
            return "なし"
        if not isinstance(value, dict):
            return value
        if "claim" in value:
            return value["claim"] + "（" + "、".join(c["source"] for c in value["citations"]) + "）"
        return encode(value)
    for edit in changes:
        group = edit["group"]
        if group == "sql" and not sql:
            yield "計算式の変更あり。下のSQLと /impact で変更前後を照合してください。"
        else:
            yield (f"{groups[group]} {edit['name']}　{describe(edit['before'])} → "
                   f"{describe(edit['after'])}")


def changes_text(data):
    status = "採用履歴あり" if data["adopted"] else "未採用"
    lines = [f"モデルの変更　{data['base']} → {data['version']}（{status}）", data["reason"],
             "これまでの採用版　" + ("、".join(data["versions"]) or "なし")]
    if "impact" not in data:
        return "\n".join(lines + ["最初の版です。比較する旧版はありません。"])
    lines.extend(_edits(data["changes"], sql=True))
    result = data["impact"]
    lines.append(f"提出前の旧版の試算を再計算　対象 {result['checked']}件、変化 {len(result['changes'])}件")
    for row in result["changes"]:
        label = row.get("case_id", "番号なし")
        note = "範囲外　" if row["run"] in data.get("outside", []) else ""
        lines.append(f"{note}{label}　{row['run']}　{encode(row['before'])} → {encode(row['after'])}")
    lines.append("原記録は変更していません。同じ案件番号・入力の繰り返しは直近の1回にまとめています。")
    return "\n".join(lines)


def mapping_text(data):
    binding = data["binding"]
    lines = [f"列の対応を確認　{data['id']}　試算前",
             f"{binding['source']} {data['title']}　採用版 {binding['version']}　{data['cases']}件",
             "案件の識別欄　" + binding.get("key", "指定なし。同じ入力の別案件は識別できません")]
    for f in data["fields"]:
        unit = f"（{f['unit']}）" if f["unit"] else ""
        title = "明細" if f["group"] == "items" else "案件"
        lines.append(f"・{title} {f['meaning']}{unit} ← {f['header'] or '対応なし'}")
        if f["header"] in data.get("reasons", {}):
            lines.append("　仮の対応　" + data["reasons"][f["header"]])
        if f.get("relation"):
            lines.append("　" + f["relation"])
    if data["unmapped"]:
        lines.append("使わない列　" + "、".join(data["unmapped"]))
    lines.append("原表の先頭の例")
    for row in data["sample"]:
        lines.append(f"{row['row']}行　" + "　".join(f"{k}={v if v is not None else '空欄'}"
                                                 for k, v in row["values"].items()))
    lines.append("意味が違うときは、正しい見出しを伝えて再提出してください。")
    if "token" in data:
        lines.extend(["確認するとこの表を試算し、同じ書式の次の表でも再利用できます。",
                      f"/confirm {data['id']} {data['token']}"])
    else:
        lines.append(f"手元で /mapping {data['id']} を開いてください。")
    return "\n".join(lines)


def summary(action, data):
    if "error" in data:
        return "処理を保留しました。\n" + failure(data)
    if action == "ask_user":
        if "missing" in data:
            return "\n".join([f"確認したい点　{data['id']}", data["question"], "",
                              "まだ分からない点　" + data["missing"], "読み取った内容",
                              *["・" + s for s in data["concepts"]]])
        score = data.get("comparison")
        details = ([f"試算した候補 {score['tested']}件のうち、結果が分かれたのは {score['informative']}件。"
                    f"この例で仮説の組の {score['different_pairs']}/{score['pairs']} を区別できます。"]
                   if score else [])
        return "\n".join([f"確認したい点　{data['id']}", data["question"], "",
                          "判断が分かれる例", data["witness"], *details, "",
                          "読み取った内容", *["・" + s for s in data["concepts"]],
                          *[f"仮説 {n}　{h}" for n, h in enumerate(data["hypotheses"], 1)]])
    if action == "report_error":
        next_step = {
            "input": "同一案件の番号と訂正後の原文を照合します。",
            "exception": "対象と対象外の違いが分かる例を確認します。",
            "revision": "変更の根拠、発効日、旧規則の終了日を確認します。",
            "interpretation": "元の規定と今回の入力の意味を照合します。",
            "unknown": "まず案件番号と転記を照合し、次に例外や規則の改訂を調べます。",
        }[data.get("category", "unknown")]
        return f"指摘 {data['id']} を {data['run']} に記録しました。対象を保留します。\n{next_step}\n{data['question']}"
    if action == "propose_model":
        checks = data["checks"]
        if not checks["passed"]:
            message = f"候補 {data['id']} は検査に失敗しました。採用版は変更していません。\n" + failure(checks)
            if checks.get("failures"):
                message += "\n/review で式、入力と期待値を確認してください。"
            return message
        repair = (f"元の案 {data['repair_of']} で行の定義が全試験と不一致だったため、"
                  "列を明細に対応付けて再検査しました。\n") if data.get("repair_of") else ""
        return (repair + f"候補 {data['id']} の自己検査を通過しました。独立検査と採用はこれからです。\n"
                f"新規 {checks['new']}件、旧版 {checks['replayed']}件（変更 {len(checks['replaced'])}件）、"
                f"必須入力の欠損 {len(checks['missing_checked'])}件。\n"
                "「候補を確認」または /review で根拠と試験内容を確認してください。")
    if action == "run_table":
        if data.get("status") == "needs_mapping":
            proposal = {k: v for k, v in data["binding"].items() if k != "version"}
            return ("列を区別できないため試算していません。確認する項目　" + "、".join(data["missing"]) +
                    "\n見出し　" + "、".join(data["headers"]) +
                    "\n「表から試算」で選ぶか /map で修正してください。\n対応案　" + encode(proposal))
        if data.get("status") == "awaiting_mapping":
            return mapping_text(data)
        lines = [f"表の試算 {data['id']}　採用版 {data['binding']['version']}　{len(data['runs'])}件",
                 "列の対応　" + encode(data["binding"]), "適用範囲　" + data["scope"]]
        for run in data["runs"]:
            out = run["output"]
            why = out.get("reason", "")
            value = (str(out["result"]) + "　" + out["basis"] if out["result"] is not None else
                     ("実行失敗 " if run["status"] == "error" else "保留 ") +
                     REASONS.get(why, why) + " " + out.get("field", ""))
            lines.append(f"{run['key']}　行 {encode(run['rows'])}　{run['id']}　{value}" +
                         ("　" + "、".join(out["sources"]) if out.get("sources") else ""))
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
        if data.get("case_id"):
            lines.append("案件番号　" + data["case_id"])
        if out["result"] is not None:
            lines.append("結果　" + str(out["result"]))
        else:
            why = out["reason"]
            lines.append(("実行失敗　" if data["status"] == "error" else "保留　")
                         + REASONS.get(why, why) + "　" + out.get("field", ""))
            if out.get("sources"):
                lines.append("確認する資料　" + "、".join(out["sources"]))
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
    if review.get("sql_edit"):
        edit = review["sql_edit"]
        lines.append(f"計算式の一箇所を変更　{edit['before']} → {edit['after']}")
    if review.get("test_amendment"):
        note = review["test_amendment"]
        lines.append(f"手元で候補 {note['version']} の公開試験 {note['test']} の期待値を訂正　"
                     f"{encode(note['before'])} → {encode(note['expected'])}　{note['reason']}　"
                     f"{note['source']}「{note['quote']}」")
    if review.get("repair_of"):
        lines.append(f"元の案 {review['repair_of']} で全試験が明細行を使っていました。"
                     "入力定義を明細に移し、元の SELECT の job が明細を読むように補っています。"
                     "業務がこの単位で扱えるか確認してください。")
    if report.get("impact"):
        if state.get("active") and state["active"]["id"] == arg.get("base"):
            lines.extend(_edits(difference(state["active"]["model"], arg["model"])))
        impact = report["impact"]
        if "checked_total" in impact:
            lines.append(f"旧版の異なる案件と入力を全{impact['checked_total']}件再試算。"
                         f"変更 {impact['changes_total']}件。直近{impact['checked']}件のうち変更した案件を表示します。")
        else:
            lines.append(f"旧版の異なる案件と入力を {impact['checked']}件再試算。"
                         f"変更 {len(impact['changes'])}件。")
        if impact["omitted"]:
            lines.append(f"/impact {version} で上限なく確認できます。")
        kinds = {"changed": "結果変更", "detail": "根拠・詳細変更", "now_held": "新たに保留",
                 "now_decisive": "保留を解除", "error": "処理失敗"}
        for change in impact["changes"]:
            marker = "指摘済み" if change["reported"] else "影響を確認"
            lines.append(f"{change['run']}　{change.get('case_id', '')}　{marker}（{kinds[change['kind']]}）"
                         f"{encode(change['before'])} → {encode(change['after'])}")
    if not report["passed"]:
        lines.extend(["検査失敗", failure(report)])
        if report.get("failures"):
            model = arg["model"]
            lines.extend(["", "期待値と計算式の両方を原文と照合してください。", model["purpose"]])
            cases = {}
            if state.get("active") and state["active"]["id"] == arg.get("base"):
                cases.update((t["id"], t["input"]) for t in state["active"]["tests"])
            for t in arg["tests"] + arg.get("changes", []):
                if "input" in t:
                    cases[t["id"]] = t["input"]
            for f in report["failures"][:10]:
                if f["id"] in cases:
                    lines.append(f"{f['id']}　入力 {encode(cases[f['id']])}")
            lines.append("候補の計算式　" + model["sql"])
            if review["current"]:
                lines.append(f"期待値が正しい場合、/repair {version} で式だけの修正を依頼できます。")
            lines.append("候補の試験の期待値だけが誤っていれば、根拠を確認して /amend で訂正できます。")
            for rule in model["rules"]:
                lines.append(f"{rule['id']}　{rule['claim']}")
                for ref in rule["citations"]:
                    lines.append(f"  {ref['source']}「{ref['quote']}」")
        return "\n".join(lines)
    lines.extend([arg["reason"], *model_lines(arg["model"]), "", "規則ごとの根拠"])
    for rule in arg["model"]["rules"] + arg["model"].get("concepts", []):
        for ref in rule["citations"]:
            doc = next((d for d in state["sources"] if d["id"] == ref["source"]), None)
            place = "撤回済み"
            if doc:
                position = cite(state, ref)
                place = f"{doc['title']} {position['line']}行" + ("" if position["unique"] else "（同文複数）")
                if doc["kind"] == "relay":
                    place += "（中継、原本の確認が必要）"
            lines.append(f"{rule.get('id', rule.get('field'))}　{ref['source']} {place}「{ref['quote']}」")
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
    notes = review_notes(state, arg["model"], report["tests"])
    if notes:
        lines.append("\n引用元の本文に同じ表記がありません。換算や導出の根拠を確認してください。")
        lines.extend(notes)
    if arg["base"] == "new" and not arg["answers"]:
        requests = confirmation_requests(state)
        if requests:
            lines.append("\n資料に確認の指示があります。候補に回答の記録がないので、確定済みか確認してください。")
            lines.extend(requests[:12])
    check = review.get("independent")
    if check:
        lines.append("\n利用者の独立検査（端末内に保存、学習者には非開示）")
        for r in check["results"]:
            lines.append(f"{r['id']}　{'一致' if r['matched'] else '不一致'}　{encode(r['input'])}　"
                         f"期待 {encode(r['expected'])}　実行 {encode(r['actual'])}")
        if check["failed"]:
            lines.append("不一致が残っているため採用できません。修正を依頼してください。")
        if check["uncovered"]:
            lines.append("改訂範囲の確認が必要　" + "、".join(check["uncovered"]))
        if check.get("closed"):
            table = check["closed"]
            lines.append(f"全組合せの照合　{table['total']}通り。残り {len(table['remaining'])}通り")
            lines.extend("　" + encode(case) for case in table["remaining"])
        if check.get("suggestions"):
            lines.append("未検査の入力例　適用できるかを確かめ、正解は資料から独立に求めてください。")
            for option in check["suggestions"][:4]:
                value = encode(option["input"])
                if len(value) > 600:
                    value = "「別の例で検査」で開けます"
                lines.append(f"・{option['reason']}　{value}")
    if review["current"] and check and check["ready"]:
        lines.extend(["\n引用が規則を裏付けるか、意味・単位・適用範囲・例外・権限を確認してください。",
                      "有限例の検査です。この業務の手元の試算にのみ採用します。",
                      f"/adopt {version} {review['token']}"])
    elif review["current"]:
        if check and check.get("closed"):
            lines.append("「別の例で検査」または /test で、全組合せの正解を資料から独立に入力してください。")
        else:
            lines.append("手元で「別の例で検査」を開くか /test で、候補にない入力と正解を確認してください。")
        lines.append(f"コマンドからの検査　--verify {version} {review['token']} -")
        lines.append("検査後は再度 --review で結果と最新の確認番号を表示してください。")
    else:
        lines.append("現在の採用対象ではありません。")
    return "\n".join(lines)
