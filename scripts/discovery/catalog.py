"""Search local business descriptions without giving one MCP access to another."""
from contextlib import closing
from pathlib import Path
import re
import sqlite3
import unicodedata

from .common import Problem, require
from .journal import Stream
from .materials import ROOT


def project_root(directory):
    base = Path(directory).resolve()
    require(not any(base.is_relative_to(ROOT / item) for item in
                    ("research", "examples/v02/final", ".git")), "isolated_area")
    return base


def project_path(directory, name):
    require(re.fullmatch(r"[\w-]{1,48}", name) and
            not re.fullmatch("(?i)con|prn|aux|nul|com[0-9]|lpt[0-9]", name), "invalid_project",
            "業務名には48字以内の文字・数字・_・- が使えます")
    base = project_root(directory)
    path = base / name / "journal.sqlite3"
    require(path.resolve() == path, "invalid_project_directory")
    return path


def _terms(value):
    value = unicodedata.normalize("NFKC", value).casefold()
    words = re.findall(r"[\w]+", value)
    ignore = {"する", "した", "です", "ます", "くだ", "ださ", "さい", "して", "たい", "処理", "計算",
              "試算", "確認", "業務", "依頼", "してく", "てくだ", "くださ", "ださい", "ください"}
    return {w[i:i+n] for w in words for n in (2, 3, 4) for i in range(len(w)-n+1)
            if w[i:i+n] not in ignore}


def _entry(name, state, request):
    active = state["active"]
    if not active:
        return {"name": name, "version": None, "purpose": "未採用", "score": 0, "paused": True}
    model = active["model"]
    labels = [name, model["purpose"], model["scope"]]
    labels.extend(f["meaning"] for f in model["inputs"] + model.get("items", []))
    labels.extend(a for c in model.get("concepts", []) for a in c.get("aliases", []))
    overlap = _terms(request) & set().union(*(_terms(label) for label in labels))
    score = sum((len(bit)-1)**2 for bit in overlap)
    if request and request.strip().casefold() == name.casefold():
        score += 10000
    return {"name": name, "version": active["id"], "purpose": model["purpose"], "score": score,
            "paused": bool(state.get("revisions") or active.get("withdrawn") or state["questions"])}


def catalog(directory, request=""):
    base = project_root(directory)
    require(len(request) <= 2000, "invalid_text", "request")
    entries = []
    for child in base.iterdir() if base.is_dir() else []:
        try:
            path = project_path(base, child.name)
            if not path.is_file():
                continue
            with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
                state = Stream(db).state()
            entries.append(_entry(child.name, state, request))
        except (Problem, OSError, sqlite3.Error):
            continue
    entries.sort(key=lambda item: (-item["score"], item["paused"], item["name"]))
    # Similarity suggests a project. It is never authority to switch or to send a request.
    choice = None
    if entries and entries[0]["score"] > 0 and not entries[0]["paused"]:
        if len(entries) == 1 or entries[0]["score"] > 1.4 * entries[1]["score"]:
            choice = entries[0]["name"]
    return {"projects": entries, "suggestion": choice}


def catalog_text(data):
    lines = ["端末内の業務一覧。選択するまで業務を切り替えません。"]
    if data["suggestion"]:
        lines.append("依頼に近い業務　/switch " + data["suggestion"])
    else:
        lines.append("候補の目的を確認して /switch 業務名 を入力してください。新しい名前で新規作成できます。")
    for item in data["projects"]:
        status = "（要確認）" if item["paused"] and item["version"] else ""
        lines.append(f"{item['name']}　{item['version'] or ''}{status}　{item['purpose']}")
    return "\n".join(lines)
