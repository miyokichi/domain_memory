"""Controlled development checks of field changes, dates, exceptions and withdrawal.

The model edits in this file are scripted test inputs. No language-model performance is measured.
"""
from decimal import Decimal
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from offline import ROOT

sys.path.insert(0, str(ROOT))
from scripts.discovery.common import Problem, digest, require
from scripts.discovery.domain import Domain
from scripts.discovery.mcp import invoke

NOTES = [
    "受付日と袋数を記録。受取袋数の2倍が回収点。必要な値がなければ保留。",
    "改訂。2027-02-01から袋数の代わりに重量を記録。g欄の値を100で割り端数を切り捨てる。",
    "単位変更。2027-03-01から整数のkg欄だけで量を受け付ける。1kgにつき10点。g欄からの補完は禁止。",
    "改訂。2027-04-01から臨時の加点を行う。重量による点数に2点加える。",
    "特例の終了。2027-04-16から加点しない。以前の受付分には遡及しない。",
    "再確認。2027-04-01から2027-04-15までの受付だけ、重量による点数に2点加える。",
]
DATES = ("01-31", "02-01", "02-28", "03-01", "03-31", "04-01", "04-15", "04-16", "04-17")
START = (None, "02-01", "03-01", "04-01", "04-16", "04-01")
SPECS = [dict(name="day", type="date", meaning="受付日"),
         dict(name="bags", type="integer", meaning="受取袋数", unit="袋", min=0, optional=True),
         dict(name="grams", type="integer", meaning="重量", unit="g", min=0, optional=True),
         dict(name="kilos", type="integer", meaning="重量", unit="kg", min=0, optional=True)]


def inputs(step, when, n):
    data = dict(day="2027-" + when, bags=n)
    if step >= 1:
        data["grams"] = 300*n+55
    if step >= 2:
        data["kilos"] = n
    return data


def model(step, refs):
    points = "bags*2"
    if step >= 1:
        points = f"CASE WHEN day < '2027-02-01' THEN {points} ELSE grams/100 END"
    if step >= 2:
        points = f"CASE WHEN day < '2027-03-01' THEN {points} ELSE kilos*10 END"
    if step >= 3:
        special = "day >= '2027-04-01'" if step == 3 else "day BETWEEN '2027-04-01' AND '2027-04-15'"
        points = f"({points}) + CASE WHEN {special} THEN 2 ELSE 0 END"
    sql = (f"WITH computed AS (SELECT {points} AS score FROM job) SELECT score AS result, "
           "'r' AS basis, CASE WHEN score IS NULL THEN '当時の必要値なし' END AS reason FROM computed")
    return {"purpose": "回収点を求める", "scope": "受付日ごとの測定方式",
            "inputs": SPECS[:min(step+2, 4)], "sql": sql,
            "rules": [dict(id="r", citations=refs, claim=" ".join(ref["quote"] for ref in refs))]}


def reference(step, case):
    """Arithmetic in Python, independent of SQL and runtime output."""
    day = int(case["day"][5:].replace("-", ""))
    if step == 0 or day < 201:
        return 2 * case["bags"] if "bags" in case else None
    if step == 1 or day < 301:
        return int(Decimal(case["grams"]) / 100) if "grams" in case else None
    if "kilos" not in case:
        return None
    extra = (step == 3 and day >= 401) or (step >= 4 and 401 <= day <= 415)
    return case["kilos"] * 10 + int(extra)*2


def expectation(step, case):
    result = reference(step, case)
    exp = dict(result=result, basis="r")
    if result is None:
        exp["reason"] = "当時の必要値なし"
    return exp


def submit(dm, step, refs, active):
    ref = refs[-1]
    patch = []
    if active:
        for test in active["tests"]:
            latest = expectation(step, test["input"])
            if latest != test["expect"]:
                patch.append(dict(id=test["id"], why=NOTES[step], expect=latest, **ref))
    tests = []
    for i, day in enumerate(DATES):
        case = inputs(step, day, 2 + step)
        tests.append(dict(id=f"t{step}_{i}", input=case, expect=expectation(step, case)))
    arg = dict(base=active["id"] if active else "new", reason=NOTES[step], answers=[], tests=tests,
               changes=patch, model=model(step, refs))
    proposal = invoke(dm, "propose_model", arg)
    require(proposal["status"] == "candidate", "proposal_failed", str(proposal))
    review = dm.review()
    case = inputs(step, START[step] or "01-31", 20 + step)
    check = dm.verify_example(review["version"], review["token"], case, reference(step, case))
    require(check["matched"], "private_mismatch")
    dm.adopt(review["version"], dm.review()["token"])
    return proposal["id"], len(patch)


def verify(dm, step, version):
    decision_count = held = 0
    prior = []
    for i, day in enumerate(DATES):
        case = inputs(step, day, 11)
        for field in [None, *sorted(set(case) - {"day"})]:
            trial = {k: v for k, v in case.items() if k != field}
            run = dm.run_case(version=version, case_id=f"R-{i}-{field}", inputs=trial)
            expected = expectation(step, trial)
            require(run["output"] == expected and run["status"] != "error", "wrong_decision", str(trial))
            prior.append((run["id"], digest(dm.history(run["id"]))))
            if expected["result"] is None:
                held += 1
            else:
                decision_count += 1
    return prior, decision_count, held


def exercise(path):
    refs, history, versions = [], [], []
    calculated = held = changed = 0
    for step, note in enumerate(NOTES):
        dm = Domain(path)
        active = dm.inspect()["active"]
        if step == 5:
            dm.withdraw(refs[3]["source"], "原本の配布に誤りがあり再発行")
            check = dm.run_case(version=active["id"], inputs=inputs(step, "04-01", 9))
            require(check["output"].get("reason") == "withdrawn_evidence", "withdrawal_failed")
            del refs[3]
        doc = dm.source(f"回収点の規定{step}", note)
        ref = dict(source=doc["id"], quote=note)
        refs.append(ref)
        if active:
            require("pending_revision" in doc, "missed_change")
            scope = {"date_field": "day", "from": "2027-"+START[step]}
            if step == 5:
                scope["through"] = "2027-04-15"
            dm.scope_revision(doc["id"], note, scope)
            if step < 5:
                for day in DATES:
                    case = inputs(step-1, day, 13)
                    out = dm.run_case(version=active["id"], case_id=f"guard-{day}", inputs=case)["output"]
                    if day >= START[step]:
                        require(out.get("reason") == "pending_revision", "unguarded", day)
                    else:
                        require(out == expectation(step-1, case), "wrong_guard", day)
        version, replaced = submit(dm, step, refs, active)
        versions.append(version)
        runs, done, blocked = verify(dm, step, version)
        history.extend(runs)
        calculated += done
        held += blocked
        diff = dm.changes(version)
        require(diff["versions"] == versions and diff["adopted"], "version_loss")
        impact = diff.get("impact", {}).get("changes", [])
        for delta in impact:
            old = dm.history(delta["run"])["data"]
            require(delta["after"] == expectation(step, old["inputs"]), "wrong_replay")
        changed += len(impact)
        print(step, version, "decisions", done, "holds", blocked, "regression changes", replaced,
              "past changes", len(impact))
    for key, checksum in history:
        require(digest(dm.history(key)) == checksum, "history_changed")
    # The same label with a new unit must not silently change the meaning of past raw values.
    table = dm.source("新しい計量表.csv", "受付日,重量（g）\n2027-04-01,2000")["id"]
    try:
        dm.run_table(version=version, source=table, columns={"day": "受付日", "kilos": "重量（g）"})
    except Problem as exc:
        require(exc.code == "confirm_header_unit", "unexpected_failure", str(exc))
    else:
        raise AssertionError("unit mismatch")
    print("total", calculated, "calculated", held, "held", len(history), "preserved", changed, "changed")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        exercise(Path(tmp) / "sample.sqlite3")
