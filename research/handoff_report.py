"""Render the checked B5 packets. The report itself is never an authority."""


def _table(lines, headers, rows):
    def line(row):
        return "| " + " | ".join(str(x).replace("|", "&#124;").replace("\n", " ") for x in row) + " |"
    lines.extend([line(headers), line(["---"] * len(headers)), *map(line, rows), ""])


def _mapping(lines, body):
    context = body["archive"]["context"]
    names = {d["temporary_id"]: d["proposed_name"] for d in context["definitions"]["definitions"]}
    headers = [names[k] for k in context["domain"]["axes"]] + ["使用資格"]
    _table(lines, headers, [row["state"] + ["可" if row["eligible"] else "不可"]
                            for row in body["mapping"]])


def markdown(runs, checks):
    eligible = [k for k, v in checks.items() if v[-1]["can_shadow_eligibility"]]
    lines = ["# B5　使用資格の候補と現在の根拠", "",
             "**合成試験に限る。** 現在の親版と根拠で、個々の観測の使用資格を並行比較する準備が"
             f"できる分岐は {', '.join(eligible) or 'なし'}。各分岐の回答は独立している。",
             "実資料での意味・適用範囲と独立した使用可否の確認が不足している。"
             "別ロットで予測を先に固定し、独立した根拠で反例の有無を確認する。",
             "「可」はこの規定での使用資格を表す。セルの選択、合否判定、公開は全経路で禁止。"
             "この表は出力時点の記録で、利用直前に親版と最新の証拠を再照合する。", "",
             "## 結合経路", ""]
    pairs = runs["original"][0]["body"]["integration"]["pairs"]
    _table(lines, ["3Aの対", "観測", "不足", "次の調査"],
           [[p["case_id"], ", ".join(p["pair"]), ", ".join(p["missing"]), p["next_action"]] for p in pairs])
    saved = runs["saved_b3"][0]["body"]["integration"]
    lines.extend([f'B3で全属性が既知の観測は {", ".join(saved["known"])}。'
                  f'比較可能な観測は {len(saved["accepted"])} 件。独立した使用可否の記録がない。', ""])
    reasons = dict(axis_context_unverified="対象・単位・座標系", meaning_unverified="意味確認",
                   missing_aggregation_population="集計母集団", missing_aggregation_window="集計範囲",
                   missing_scope="適用範囲", unknown="不明な属性", novel="未登録語")
    _table(lines, ["B3の観測", "不足・要確認"],
           [[k, "、".join(reasons.get(x, x) for x in v)] for k, v in saved["excluded"].items()])
    bridge = runs["bridge"][0]["body"]
    joined = bridge["integration"]
    lines.extend([f'合成結合試験は意味確認済み {len(joined["accepted"])} 件、'
                  f'可否確認 {len(joined["eligibility_reviews"])} 件、未回答 '
                  f'{", ".join(bridge["analysis"]["unanswered"])}。残る仮説は {bridge["remaining"]} 個。', ""])
    lines.extend(f'- {p["question"]}' for p in bridge["analysis"]["ranked"])
    lines.extend(["", "## B4の独立合成分岐", ""])
    branches = {k: v for k, v in runs.items() if v[-1]["body"]["archive"]["context"]["route"] == "b4"}
    ctx = next(iter(branches.values()))[-1]["body"]["archive"]["context"]
    scope = ctx["domain"]["scope"]
    lines.extend([f'親版 {ctx["parent_version"]}、定義 {ctx["definitions"]["version"]}。'
                  f'規定{scope["rule"]} 第{scope["revision"]}版、{scope["purpose"]}。'
                  f'対象は {scope["product"]} / {scope["process"]} / {scope["item"]} / {scope["line"]}、'
                  f'帳票 {scope["family"]}（{scope["form_revision"]}）。'
                  f'集計条件は{scope["aggregation_population"]}、{scope["aggregation_window"]}。', "",
                  "親版には既存の合成v4を実験用に指定した。意味と範囲は配布実験の仮定。"
                  "個別の意味確認ID、単位と座標系の独立記録は配布実験に含まれない。"
                  "明示した状態以外、別目的、別規定版への適用は対象外。", ""])
    for d in ctx["definitions"]["definitions"]:
        lines.append(f'- {d["proposed_name"]}（{d["subject"]}）の適用外は「{"、".join(d["exclude"])}」。')
    lines.append("")
    overview = []
    for key, packets in branches.items():
        body = packets[-1]["body"]
        result = body["analysis"]
        overview.append([f'[{key}](b4/{key}/s{len(packets)-1}.json)',
                         " → ".join(str(p["body"]["remaining"]) for p in packets),
                         ", ".join(result["tables"]) or "なし", checks[key][-1]["result"],
                         result["first"] or result["action"]])
    _table(lines, ["分岐", "候補数", "残存表", "現在の扱い", "次の調査先・状態"], overview)
    for key, packets in branches.items():
        for n, packet in enumerate(packets):
            body = packet["body"]
            if not body["candidate_id"]:
                continue
            lines.extend([f'### [{key} S{n}](b4/{key}/s{n}.json)　{checks[key][n]["result"]}', "",
                          f'候補ID `{body["candidate_id"]}`', "", f'証拠ID `{body["snapshot_id"]}`', ""])
            _mapping(lines, body)
            by_id = {o["id"]: o for o in body["archive"]["observations"]}
            rows = []
            for record in body["analysis"]["confirmed"]:
                o = by_id[record["obs"]]
                ref = o["reference"]
                rows.append([record["id"], o["id"], f'{ref["document"]} 版{ref["revision"]} '
                             f'{ref["sheet"]}!{ref["measurement"]} ← {ref["note"]}', o["text"], record["quote"]])
            _table(lines, ["確認", "観測", "資料・観測先・注記元", "原文", "独立確認の引用"], rows)
            lines.extend(["以下の表は各確認と矛盾したため棄却した。", ""])
            _table(lines, ["棄却表", "矛盾した確認ID"],
                   [[t, ", ".join(ids)] for t, ids in body["analysis"]["rejected"].items()])
    lines.extend(["## 次の確認先", ""])
    for key, packets in branches.items():
        analysis = packets[-1]["body"]["analysis"]
        if analysis["action"] == "candidate_only":
            continue
        if analysis["ranked"]:
            first = analysis["ranked"][0]
            lines.append(f'- {key}　{first["question"]}（相対費用 {first["cost"]}）')
        else:
            lines.append(f'- {key}　{"。".join(analysis["investigation"])}。')
    lines.extend(["", "## 反例と撤回", ""])
    for key, packets in branches.items():
        body = packets[-1]["body"]
        for event in body["withdrawals"]:
            lines.extend([f'### {key} の再生', ""])
            _table(lines, ["時点", "残存表", "当時の状態", "最新根拠での扱い"],
                   [[f'[S{i}](b4/{key}/s{i}.json)', ", ".join(p["body"]["analysis"]["tables"]) or "なし",
                     p["body"]["analysis"]["action"], checks[key][i]["result"]] for i, p in enumerate(packets)])
            lines.extend([f'S{event["step"]} の確認 {", ".join(event["confirmation_ids"])} で '
                          f'候補 `{event["candidate_id"]}` を撤回。旧ファイルの履歴は保持する。', ""])
            for record in body["analysis"]["confirmed"]:
                if record["id"] in event["confirmation_ids"]:
                    lines.append(f'- 反例の引用「{record["quote"]}」')
            lines.extend([*body["analysis"]["investigation"], ""])
    lines.extend(["最新性は呼出側が提示する親版・根拠・撤回情報に依存する。"
                  "ハッシュだけでは本人確認、原資料の真正性、すべての入力の同時巻き戻しを検出できない。",
                  "調査記録の再生と入力の準備のみを行った。並行評価と外部照会は未実施。", ""])
    return "\n".join(lines)
