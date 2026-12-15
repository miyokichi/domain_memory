"""Create a fresh, synthetic, three-version database and export reproducible examples."""
from contextlib import closing
from pathlib import Path
import json
import sys
from .memory import Memory, dump
from .learn import learn_header, contrast

BASE = dict(product="P1", stage="etch", item="via_diameter", line="STD")
HEADER = "測定結果 / CD"
def query(value="205", day="2026-07-01", unit="nm", layout="L1", header=HEADER,
          location="評価!G8", **scope):
    q = dict(BASE, report="寸法評価", layout=layout, date=day, **scope)
    common = dict(source="lot-A.xlsx", revision=layout)
    q["cells"] = [dict(common, location="評価!D8", header="設計 / CD", value="240", unit="nm")]
    if value is not None:
        q["cells"].append(dict(common, location=location, header=header, value=value, unit=unit))
    return q


def review(no, source, revision, location, quote, kind="decision"):
    rid = "demo" + str(no)
    log = dict(id=rid+":log", role="user", text=quote, sequence=1)
    f = dict(id=rid+":1", kind=kind, status="ready", title="Via判定", scope="P1 etch STD",
             statement=quote, reuse="判定時", pending_reason=None,
             documents=[dict(source=source, revision=revision, location=location, log_ids=[log["id"]])],
             evidence=[dict(log_id=log["id"], quote=quote)])
    return dict(version=1, review_id=rid, session_id="demo", focus="", new_from=1,
                log=[log], findings=[f])


def rule(no, threshold, start, rev):
    return dict(BASE, kind="rule", source="GDR.pdf", revision=rev, location="§3",
                start=start, min_nm=threshold, finding_id=f"demo{no}:1")


def test(name, q, result, rule_rev="A", reason=None):
    e = dict(result=result)
    if rule_rev:
        e["rule.revision"] = rule_rev
    if reason:
        e["reason"] = reason
    else:
        e["cell.location"] = q["cells"][-1]["location"]
    return dict(name=name, query=q, expect=e)


def suite(revised):
    data = [
        test("lower", query("199", "2026-05-31"), "NG"),
        test("boundary", query("200", "2026-05-31"), "OK"),
        test("moved", query("201", "2026-05-31", location="評価!M12"), "OK"),
        test("units", query("0.200", "2026-05-31", "µm"), "OK"),
        test("design only", query(None, "2026-05-31"), "UNKNOWN", "A", "missing_measurement"),
        test("layout", query(layout="L2", day="2026-05-31"), "UNKNOWN", "A", "missing_measurement"),
        test("other line", query(line="OLD"), "UNKNOWN", None, "no_rule"),
        test("other item", query(item="width"), "UNKNOWN", None, "no_rule"),
        test("current", query(), "NG" if revised else "OK", "B" if revised else "A"),
        test("effective day", query("209", "2026-06-01"), "NG" if revised else "OK", "B" if revised else "A"),
        test("new boundary", query("210"), "OK", "B" if revised else "A")]
    return data


def run(mem, export=None):
    require_empty = mem.version()[0] == 0 and not mem.db.execute("SELECT 1 FROM drafts").fetchone()
    if not require_empty:
        raise ValueError("Use a fresh database for the demo")
    r1 = review(1, "GDR.pdf", "A", "§3", "GDR.pdf A §3 2026-01-01 から実測200 nm以上")
    r2 = review(2, "lot-A.xlsx", "L1", "評価!G8",
                "lot-A.xlsx L1 評価!G8 測定結果 / CD はエッチング後の実測径。設計欄は使わない。", "correction")
    r3 = review(3, "GDR.pdf", "B", "§3", "GDR.pdf B §3 2026-06-01 からSTDの下限は210 nm")
    q = query()
    history = []
    for n, snap in enumerate([r1, r2, r3], 1):
        mem.import_review(snap)
        if n == 2:
            patch = learn_header(mem, "demo2:1", q, "評価!G8")
        else:
            patch = rule(1, 200, "2026-01-01", "A") if n == 1 else rule(3, 210, "2026-06-01", "B")
        cases = [test("no measurement mapped", query(None, "2026-05-31"), "UNKNOWN", "A", "missing_measurement")] if n == 1 else suite(n == 3)
        draft = mem.propose(patch)["draft"]
        if n == 2:
            candidate = mem.review_binding(draft)
            mem.confirm_binding(draft, "demo-only", candidate["candidate_hash"])
        report = mem.evaluate(draft, cases)
        release = mem.approve(draft, cases, "demo-only")
        answer = mem.check(q)
        history.append(dict(release=release, answer=answer, tests=report["tests"]))
        if export:
            for key, data in (("review", snap), ("patch", patch), ("suite", cases)):
                write(export / f"{n}_{key}.json", data)
    ab = [dict(design=240, measured=180, result="NG"), dict(design=230, measured=210, result="OK")]
    cd = [dict(design=240, measured=200), dict(design=210, measured=190)]
    inquiry = dict(samples=ab, probes=cd)
    if export:
        write(export / "query.json", q)
        write(export / "contrast.json", inquiry)
    return dict(history=history, impact=list(mem.impact()), contrast=contrast(**inquiry))


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def main():
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    with closing(Memory(sys.argv[1] if len(sys.argv)>1 else ":memory:")) as mem:
        data = run(mem)
        for item in data["history"]:
            r, a = item["release"], item["answer"]
            print(f'v{r["version"]}  {a["result"]:7}  {a.get("reason", "margin = " + a.get("margin_nm", "")+" nm")}  /  tests = {len(item["tests"])}')
        print("再確認対象の判定ID", [i["decision_id"] for i in data["impact"]])
        print("仮説を区別する例", dump(data["contrast"]["next"]))


if __name__ == "__main__":
    main()
