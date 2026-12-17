"""Conservative review of additions after a model is already in use.

Detection only opens a question. A document cannot switch off a rule, install
a replacement, grant itself authority or choose its own applicability.
"""
import re
import unicodedata

from .common import obj, require, text
from .engine import _check_record, _typed


def _normalize(value):
    return unicodedata.normalize("NFKC", value).strip().casefold()


def expand_sql_edit(active, arg):
    """Accept a single, unambiguous text edit. Persist the fully expanded model."""
    model = arg.get("model")
    if not isinstance(model, dict) or not isinstance(model.get("sql"), dict):
        return arg
    require(active and arg.get("base") == active["id"], "stale_base")
    edit = obj(model["sql"], ("before", "after"), field="sql")
    before = text(edit["before"], "before", 12000)
    after = text(edit["after"], "after", 12000)
    sql = active["model"]["sql"]
    start = sql.find(before)
    require(start >= 0 and sql.find(before, start + 1) < 0 and before != after, "ambiguous_sql_edit")
    rewritten = sql[:start] + after + sql[start + len(before):]
    return dict(arg, model=dict(model, sql=rewritten))


def suspect(state, data):
    active = state["active"]
    if not active:
        return None
    body = _normalize(data["text"])
    title = _normalize(data["title"])
    if re.search(r"改[訂定廃]|廃止|撤回|規[定則程].{0,12}(?:変更|更新|差替)|優先.{0,5}変更|"
                 r"適用開始|旧版|失効|矛盾|改正|supersed|repeal|abolish|replace[sd]? (?:the )?(?:old|previous)",
                 title + "\n" + body):
        return "改廃または矛盾を示す記述"
    if re.search(r"(?:特例|例外|基準|上限|下限|計算式|換算|単位|倍率|料率|配点|判定条件|対象範囲)"
                 r"[^。\n]{0,24}(?:変更|終了|見直|差し替|切り替|切替|追加|撤廃|引き上げ|引き下げ)|"
                 r"(?:(?:今日|本日|明日|来(?:週|月|年|期)|次回|\d+[年月日])(?:から|より|以降)|今後|以後)"
                 r"[^。\n]{0,32}(?:一律|変更|新設|改め|適用|対象外|無料|有料|倍|廃止|免除|ではなく|とする)",
                 title + "\n" + body):
        return "適用条件や計算方法の変更を示す記述"
    for rule in active["model"]["rules"]:
        for ref in rule["citations"]:
            quote = _normalize(ref["quote"])
            if not re.search(r"\d", quote):
                continue
            # Only flag a literal near-copy with different numeric values.
            for fragment in re.split(r"[。\n！？]", quote):
                parts = re.split(r"\d+(?:\.\d+)?", fragment)
                if len(parts) < 2 or len(parts) > 16 or len("".join(parts)) < 3 or len(fragment) > 512:
                    continue
                pattern = r"(?<!\d)" if not parts[0] else ""
                pattern += r"\d+(?:\.\d+)?".join(re.escape(p) for p in parts)
                if not parts[-1]:
                    pattern += r"(?![\d.])"
                if any(m[0] != fragment for m in re.finditer(pattern, body)):
                    return f"規則 {rule['id']} と数値が異なる類似の記述"
    # Incoming case tables are separately reviewed column-by-column. Prose
    # documents may change a rule even if the change is wholly paraphrased.
    if data["kind"] == "document" and not title.endswith((".csv", ".tsv", ".xlsx")):
        return "採用後に追加された文書"
    if data["kind"] == "relay" and (title.endswith((".md", ".txt")) or
                                   re.search(r"規程|規則|規定|手順|仕様|方針|policy|manual", title)):
        return "中継された規程・手順"
    return None


def check_scope(model, scope):
    obj(scope, (), ("match", "date_field", "from", "through"))
    fields = {f["name"]: f for f in model["inputs"]}
    match = scope.get("match", {})
    require(isinstance(match, dict), "invalid_revision_scope")
    for name, value in match.items():
        require(name in fields and value is not None and
                value != "" and not (isinstance(value, str) and not value.strip()) and
                not _check_record([fields[name]], {name: value}), "invalid_revision_scope", name)
    if set(scope) - {"match"}:
        name = text(scope.get("date_field"), "date_field")
        require(fields.get(name, {}).get("type") == "date" and name not in match and
                ("from" in scope or "through" in scope), "invalid_revision_scope")
        for attr in ("from", "through"):
            if attr in scope:
                require(_typed(scope[attr], "date"), "invalid_revision_scope", attr)
        require(scope.get("from", "") <= scope.get("through", "9999-12-31"), "invalid_revision_scope")
    return scope


def affected(scope, inputs):
    """An absent condition cannot establish that a case is outside the change."""
    for name, expected in scope.get("match", {}).items():
        value = inputs.get(name)
        if value is not None and value != "" and value != expected:
            return False
    if "date_field" in scope:
        day = inputs.get(scope["date_field"])
        if _typed(day, "date"):
            return scope.get("from", "") <= day <= scope.get("through", "9999-12-31")
    return True


def covers(scope, inputs):
    """To count as verification, every condition must be present and in scope."""
    return (all(inputs.get(k) == v for k, v in scope.get("match", {}).items())
            and ("date_field" not in scope or _typed(inputs.get(scope["date_field"]), "date"))
            and affected(scope, inputs))
