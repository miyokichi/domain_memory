"""Literal evidence checks. These flag missing text, not the correctness of a rule."""
import re
import unicodedata

from .common import require


def _normal(text):
    return unicodedata.normalize("NFKC", text)


def _records(state, model):
    ids = {ref["source"] for r in model["rules"] + model.get("concepts", []) for ref in r["citations"]}
    return [_normal(s["text"]) for s in state["sources"] if s["id"] in ids]


def _in_text(label, documents, alternatives=()):
    """Do not mistake A in AB or 公開 in 非公開 for evidence of both labels."""
    left = r"(?<![a-zA-Z0-9_])" if re.match("[a-zA-Z0-9_]", label) else ""
    right = r"(?![a-zA-Z0-9_])" if re.search("[a-zA-Z0-9_]$", label) else ""
    occurs = re.compile(left + re.escape(label) + right)
    overlaps = [(other, pos.start()) for other in alternatives if other != label
                for pos in re.finditer("(?=" + re.escape(label) + ")", other)]
    for doc in documents:
        if label not in doc:
            continue
        for m in occurs.finditer(doc):
            if not any(m.start() >= i and doc.startswith(s, m.start()-i) for s, i in overlaps):
                return True
    return False


def check_choices(state, model):
    """Closed lists of business names must occur in the evidence, not only in test cases."""
    documents = None
    for spec in model["inputs"] + model.get("items", []):
        if spec["type"] != "text" or not spec.get("choices"):
            continue
        if documents is None:
            documents = _records(state, model)
        values = [_normal(v) for v in spec["choices"]]
        missing = [v for v in values if not _in_text(v, documents, values)]
        require(not missing, "ungrounded_choice", spec["name"] + "　" + "、".join(missing)[:320])


# SQL literals are a hint for the local reviewer only. Derived constants, conversion
# factors and computed labels can be valid even if the source uses different words.
_TOKENS = re.compile(
    r"'(?:[^']|'')*'|--[^\n]*|/\*.*?\*/|\[[^\]]*\]|"
    r"(?<![a-zA-Z0-9_])(\d+(?:\.\d+)?)(?![a-zA-Z0-9_])", re.DOTALL)


def unique_literals(sql):
    """Text hints for an edit, never automatically select or substitute a value."""
    return [m[0] for m in _TOKENS.finditer(sql)
            if (m[1] or m[0].startswith("'")) and sql.count(m[0]) == 1][:80]


def review_notes(state, model, tests):
    documents = _records(state, model)
    numbers = {m[1] for m in _TOKENS.finditer(model["sql"]) if m[1] and m[1] not in ("0", "1")}
    observed = {m[0] for doc in documents for m in re.finditer(r"\d+(?:\.\d+)?", doc)}
    labels = {t["expect"]["result"] for t in tests if type(t["expect"]["result"]) is str}
    unknown = sorted(s for s in labels if not _in_text(_normal(s), documents))
    notes = []
    if numbers - observed:
        notes.append("計算式の数値　" + "、".join(sorted(numbers - observed))[:320])
    for field in model["inputs"] + model.get("items", []):
        for attr, title in (("min", "下限"), ("max", "上限")):
            if attr not in field:
                continue
            value = str(field[attr])
            if value not in observed or value.startswith("-"):
                if not any(re.search(r"(?<![.\d])" + re.escape(value) + r"(?![.\d])", doc)
                           for doc in documents):
                    notes.append(f"入力の{title}　{field['meaning']}　{value}")
    if unknown:
        notes.append("検査例の出力名　" + "、".join(unknown)[:320])
    return notes


def confirmation_requests(state):
    """Draw the reviewer's attention to instructions, without assuming an answer is correct."""
    cues = re.compile(r"(?:責任者|担当者|担当部署|窓口)[^。\n]{0,40}(?:確認して|要確認|聞いて|尋ねて|照会して)")
    findings = []
    for source in state["sources"]:
        for sentence in re.split(r"[。！？\n]", source["text"]):
            match = cues.search(sentence)
            if match:
                fragment = sentence[max(0, match.start()-120):match.end()+80]
                findings.append(f"{source['id']}「{fragment.strip()}」")
                break
    return findings
