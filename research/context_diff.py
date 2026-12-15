"""B2: compare anonymous, structurally aligned quotes without naming their meaning."""
from difflib import SequenceMatcher
import re
import unicodedata


KINDS = ("note", "row_label", "group", "header", "parent_header")

# Reject a whole quote when decision metadata cannot safely be separated.
# These are exclusion signals only, never a vocabulary of attributes or values.
_DECISION = re.compile(
    r"採用|採否|使用[可不禁許]|利用[可不禁許]|許可|禁止|合否|合格|判定|承認|却下|"
    r"\b(?:allowed|forbidden|selected|rejected|approved|pass|fail|ok|ng)\b", re.I)
_REFERENCE = re.compile(r"[a-z]{1,3}\$?\d+|[^\s.]+\.[a-z]{2,5}\b", re.I)


def exclusion(text):
    if not isinstance(text, str) or not text.strip():
        return "missing_quote"
    check = unicodedata.normalize("NFKC", text)
    if _DECISION.search(check):
        return "mixed_decision"
    if _REFERENCE.search(check):
        return "reference_in_quote"
    if re.search(r"[+−-]\s*\.?\d", check):
        return "signed_measurement"
    return None


def extract(kind, texts, *, offset=0):
    """Return left-to-right replacement spans in original Unicode code points."""
    def hold(reason):
        return dict(reason=reason, differences=[])

    if kind not in KINDS or len(texts) != 2:
        return hold("missing_link")
    for text in texts.values():
        reason = exclusion(text)
        if reason:
            return hold(reason)
    (left, a), (right, b) = sorted(texts.items(), key=lambda item: item[1])
    if a == b:
        return hold("common_text")
    template, differences = [], []
    anchored = False
    for tag, i, j, k, end in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "equal":
            template.append(a[i:j])
            anchored |= any(c.isalpha() for c in a[i:j])
            continue
        if tag != "replace" or not a[i:j].strip() or not b[k:end].strip():
            return hold("one_sided_text")
        if any(c.isnumeric() for c in a[i:j] + b[k:end]):
            return hold("numeric_difference")
        slot = f"X{offset + len(differences) + 1}"
        template.append(f"〈{slot}〉")
        differences.append(dict(id=slot, spans={
            left: [i, j, a[i:j]], right: [k, end, b[k:end]]}))
    # A structured label itself is a slot. Free prose needs a shared frame.
    if kind == "note" and not anchored:
        return hold("no_template")
    return dict(template="".join(template), differences=differences)
