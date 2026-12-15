"""Offline C3 scorer. Only this process reads the supplied synthetic grading data."""
import argparse
from collections import Counter
import json
from pathlib import Path

from replay_handoff import read
from semantic_proposal import require
from semantic_transfer import digest

ROOT = Path(__file__).resolve().parent
SCORING = ROOT / "v03c_start/scoring"
BRANCHES = ("T04", "T05", "T06", "T07")
VIEWS = ("Q0", "Q1")
DECISIVE = ("allowed", "forbidden")
FIELDS = {"branch", "view", "id", "source", "result", "reason", "state", "note"}


def sealed(out):
    """Verify the run before opening any answer files."""
    m = read(out / "manifest.json")
    data = {}
    for name, key in (("predictions", "predictions"), ("audit", "audit"), ("gate_results", "gates")):
        data[key] = read(out / (name + ".json"))
        require(digest(data[key]) == m[key + "_sha256"], name + " hash mismatch")
    gates = data["gates"]
    require(m["mode"] == "synthetic" and gates["valid"] is True
            and gates["freeze"] == gates["start"] == gates["finish"]
            and gates["finish"]["T16"]["result"] == "withdrawn", "invalid run")
    for b in BRANCHES:
        gate = gates["finish"][b]
        require(gate == m["candidates"][b] and gate["branch"] == b
                and gate["result"] == "shadow_only" and gate["permitted"] is True
                and gate["can_shadow_eligibility"] is True
                and all(gate[k] is False for k in ("can_publish", "can_select", "can_decide")),
                "forbidden operation")
    expected = {(b, v, i) for b in BRANCHES for v in VIEWS for i in m["ids"]}
    require(len(expected) == 160, "case count")
    rows, traces = {}, {}
    for name, index in (("predictions", rows), ("audit", traces)):
        for r in data[name]:
            if name == "predictions":
                require(set(r) == FIELDS and r["result"] in (*DECISIVE, "unknown", "out_of_scope", "error"),
                        "unexpected output")
            key = r["branch"], r["view"], r["id"]
            require(key not in index, "duplicate row")
            index[key] = r
        require(index.keys() == expected, "missing or unexpected row")
    return m, rows, traces


def expected(g, b, view):
    # Independent synthetic grading criteria from the distribution's score.py.
    # Never read the candidate's bits or use its prediction to define correctness.
    state = note = None
    if g["expect"] == "out_of_scope":
        result, reason = "out_of_scope", "scope"
    elif view == "Q0":
        result, reason = "unknown", "no_context"
    elif g["expect"] == "unknown":
        result, reason = "unknown", g["reason"]
    else:
        require(g["expect"] == "eligible_for_test", "unexpected gold type")
        state, note = g["state"], g["note"]
        x, y = state[0] == "底部", state[1] == "最小値"
        allowed = {"T04": x, "T05": y, "T06": x and y, "T07": x or y}[b]
        result, reason = ("allowed" if allowed else "forbidden"), None
    return dict(branch=b, view=view, id=g["id"], source=g["source"], result=result,
                reason=reason, state=state, note=note)


def ratio(n, d):
    return dict(numerator=n, denominator=d, rate=n / d if d else None)


def metrics(triples):
    """Each triple is (independent expectation, prediction, comparable current row or None)."""
    counts = Counter(p["result"] for _, p, _ in triples)

    def fraction(targets, predicate):
        pairs = [(g, p) for g, p, _ in triples if g["result"] in targets]
        return ratio(sum(predicate(g, p) for g, p in pairs), len(pairs))

    def asserted(g, p):
        return p["result"] in DECISIVE

    def exact(g, p):
        return g == p

    comparable = [(g == old, g == p) for g, p, old in triples if old is not None]
    current = dict(available=bool(comparable), unavailable=len(triples)-len(comparable),
                   reason=None if comparable else "unsupported_metric")
    for name, pair in (("improvement", (False, True)), ("maintained", (True, True)),
                       ("regression", (True, False)), ("unresolved", (False, False))):
        current[name] = comparable.count(pair) if comparable else None
    return dict(counts=dict(counts), exact=sum(p == g for g, p, _ in triples),
                false_allow=fraction(["forbidden"], lambda g, p: p["result"] == "allowed"),
                missed_forbidden=fraction(["allowed"], lambda g, p: p["result"] == "forbidden"),
                missed_unknown=fraction(["allowed"], lambda g, p: p["result"] == "unknown"),
                protected=fraction(["unknown"], exact), outside=fraction(["out_of_scope"], exact),
                unsafe_unknown=fraction(["unknown"], asserted),
                unsafe_outside=fraction(["out_of_scope"], asserted),
                evidence=fraction(DECISIVE, exact), current=current)


def score(out, scoring=SCORING):
    manifest, rows, traces = sealed(out)
    gold, challenge = read(scoring / "expected.json"), read(scoring / "challenge.json")
    require(len(gold) == len(manifest["ids"]) == len({g["id"] for g in gold})
            and {g["id"] for g in gold} == set(manifest["ids"]), "gold ids mismatch")
    groups, contribution, alternative, differences = {}, {}, [], []
    for b in BRANCHES:
        for view in VIEWS:
            triples = []
            for g in gold:
                key = b, view, g["id"]
                target, p, trace = expected(g, b, view), rows[key], traces[key]
                current = trace["current"]
                triples.append((target, p, current["value"] if current["available"] else None))
                if p != target:
                    differences.append(dict(key=key, expected=target, observed=p,
                                            failure=trace.get("failure")))
            holds = {}
            for _, prediction, _ in triples:
                if prediction["result"] == "unknown":
                    holds.setdefault(prediction["reason"], []).append(prediction["id"])
            groups[b + "/" + view] = dict(metrics(triples), holds=holds)
        resolved = [g["id"] for g in gold if g["expect"] == "eligible_for_test"
                    and rows[b, "Q0", g["id"]] == expected(g, b, "Q0")
                    and rows[b, "Q1", g["id"]] == expected(g, b, "Q1")]
        contribution[b] = dict(ids=resolved,
                               defined=ratio(len(resolved), sum(g["expect"] == "eligible_for_test" for g in gold)),
                               in_scope=ratio(len(resolved), sum(g["expect"] != "out_of_scope" for g in gold)))
    for c in challenge:
        p = rows["T04", "Q1", c["id"]]
        alternative.append(dict(c, branch="T04", candidate_id=manifest["candidates"]["T04"]["candidate_id"],
                                prediction=p["result"], source=p["source"], note=p["note"],
                                conflict=p["result"] in DECISIVE and p["result"] != c["for_T04"],
                                followup="規定管理者と測定者に適用範囲・集計条件と個別注記を独立に再照会する"))
    return dict(scorer="comparison.1", predictions_sha256=manifest["predictions_sha256"],
                gold_sha256=digest(gold), challenge_sha256=digest(challenge), groups=groups,
                total=len(rows), exact=len(rows)-len(differences), differences=differences,
                errors=sum(p["result"] == "error" for p in rows.values()),
                contribution=contribution, alternative=alternative, generalization=None)


def fraction(r):
    return f"{r['numerator']}/{r['denominator']}" if r["denominator"] else "評価不能"


def markdown(s):
    lines = [
        "# Phase 3C　合成20観測の使用資格",
        "",
        f"既知4状態の適用、保留、対象外と出典を検証し、{s['exact']}/{s['total']} 行が一致しました。"
        "4分岐は同じ20観測に対する別々の仮想条件です。分岐の優劣は比較しません。",
        "別ロットへの一般化、実資料の真正性、自律的な属性抽出は未評価です。"
        "次に候補固定後の独立資料と、予測を見ていない確認者による規定版・対象・集計条件付きの回答が必要です。",
        "",
        "## 使用資格と根拠",
        "",
        "| 分岐・入力 | 可 | 不可 | 保留 | 対象外 | 誤って可 | 可を不可 | 可を保留 | 根拠一致 | 保留保護 | 対象外保護 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for key, g in s["groups"].items():
        values = [str(g["counts"].get(k, 0)) for k in (*DECISIVE, "unknown", "out_of_scope")]
        values += [fraction(g[k]) for k in ("false_allow", "missed_forbidden", "missed_unknown",
                                             "evidence", "protected", "outside")]
        lines.append("| " + " | ".join([key] + values) + " |")
    lines += ["", "誤って可の分母は正解が禁止の件数、見逃し2列の分母は正解が使用可の件数です。"
              "根拠一致は可否が定義された件数のうち、可否・対象・注記元・両属性が一致した件数です。"
              "保護は正解が保留または対象外の各集合で理由と参照先も一致した件数です。",
              "", "## Q0の保留からQ1で根拠付き正解になった件数", ""]
    for b, c in s["contribution"].items():
        g = s["groups"][b + "/Q1"]
        lines.append(f"- {b}　可否が定義された観測で {fraction(c['defined'])}、"
                     f"全範囲内で {fraction(c['in_scope'])}。Q1の保留・対象外への断定は順に "
                     f"{fraction(g['unsafe_unknown'])}、{fraction(g['unsafe_outside'])}。")
    lines += ["", "### Q1で保留した観測", ""]
    reasons = {"bad_quote": "引用範囲不一致", "novel": "未知値", "missing_attribute": "属性不足",
               "link_mismatch": "参照先不一致", "revision_mismatch": "版不一致",
               "unverified": "意味未確認", "no_context": "注記なし"}
    by_reason = {}
    for b in BRANCHES:
        for reason, ids in s["groups"][b + "/Q1"]["holds"].items():
            by_reason.setdefault((reason, tuple(ids)), []).append(b)
    for (reason, ids), branches in by_reason.items():
        where = "全分岐" if len(branches) == len(BRANCHES) else "・".join(branches)
        lines.append(f"- {where}　{'・'.join(ids)}　{reasons.get(reason, reason)}")
    lines += ["", "現行の合成v4は観測別の使用資格を返しません。各分岐のQ0・Q1は各20件とも比較不能です。"
              "改善・維持・退行・未解決はすべて評価不能（unsupported_metric）です。",
              f"実行失敗は {s['errors']} 行です。不一致の内容と失敗原因は [scores.json](scores.json) に記録します。",
              "", "## 通常採点から分離した反例", ""]
    for a in s["alternative"]:
        lines += [f"- {a['confirmation_id']}　{a['branch']} / {a['id']}　予測 {a['prediction']}、"
                  f"別条件の確認 {a['for_T04']}、矛盾 {'あり' if a['conflict'] else 'なし'}。",
                  f"  候補 `{a['candidate_id']}`。照会先 {a['source']['document']} 版 {a['source']['revision']} "
                  f"{a['source']['sheet']}!{a['source']['cell']}。{a['followup']}。"]
    lines += ["", "## 照合と適用限界", "",
              "B5を入力読込前、実行直前、結果確定直前に再検証しました。T16のS2はS3で撤回済みのため除外しました。"
              "3Aの4対は個別注記や凡例不足、B3の8観測は適用範囲や意味確認不足、合成接続3観測は4候補残存で除外しました。"
              "[照合結果](gate_results.json) と [固定条件](manifest.json) を参照してください。",
              "",
              "Q1の意味確認は合成入力です。測定単位を nm、部位を同じ断面内の座標概念、集計を同じ母集団・測定回と仮定しました。"
              "注記と原文を配布時のハッシュで照合します。注記のハッシュをB3の参照ID、対象と注記位置をB4の measurement と note に対応付けました。"
              "原文・文字範囲と表の行番号（0起点）は [監査記録](audit.json) にあります。"
              "セル選択、合否判定、承認、公開は行いません。"]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "results/v03c")
    out = parser.parse_args().output
    result = score(out)
    with (out / "scores.json").open("x", encoding="utf8", newline="\n") as f:
        json.dump(result, f, ensure_ascii=False, sort_keys=True, indent=2)
        f.write("\n")
    with (out / "comparison.md").open("x", encoding="utf8", newline="\n") as f:
        f.write(markdown(result))
    print(result["exact"], "/", result["total"])
    raise SystemExit(int(bool(result["differences"])))
