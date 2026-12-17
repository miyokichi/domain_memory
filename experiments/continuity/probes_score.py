"""Only loaded after all probe inputs have been fixed. Check model outputs against independent Python."""
from collections import Counter, defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.discovery.challenges import diverse_rows, suggest
from scripts.discovery.common import require
from scripts.discovery.domain import Domain
from scripts.discovery.engine import calculate, check_shape


def test_pair(kind, parameter):
    if kind == "pair":
        expr = f"kind = '{parameter['kind']}' AND city = '{parameter['city']}'"
        ignored = "CASE WHEN kind IS NOT NULL AND city IS NOT NULL THEN 0 END"
        return expr, ignored, lambda c: int(c == parameter)
    if kind == "items":
        return (f"min(sum(qty), {parameter})", f"sum(min(qty, {parameter}))",
                lambda c: min(sum(row["qty"] for row in c["items"]), parameter))
    field = "day" if kind == "date" else "n"
    value = repr(parameter)
    return f"{field} >= {value}", f"{field} > {value}", lambda c: int(c[field] >= parameter)


def score(trials):
    totals = defaultdict(Counter)
    for trial, parameter in trials:
        kind = trial["kind"]
        good, bad, expected = test_pair(kind, parameter)
        table = "items" if kind == "items" else "job"
        def model(expr):
            m = dict(trial["model"], sql=f"SELECT {expr} AS result, 'r' AS basis FROM {table}")
            check_shape(m)
            return m
        right, wrong = model(good), model(bad)
        def detects(c):
            target = expected(c)
            require(calculate(right, c)["result"] == target, "reference_disagreement", trial["id"])
            return calculate(wrong, c)["result"] != target
        require(not any(detects(c) for c in trial["public"]), "already_detected")
        original = trial["options"]
        reordered = [p["input"] for p in diverse_rows([dict(input=c) for c in original])]
        actual = suggest(trial["model"], [dict(input=c) for c in trial["public"]], [])
        require([p["input"] for p in actual[:4]] == reordered, "product_order_drift", trial["id"])
        for source, inputs in (("controls", trial["controls"]), ("options", original), ("reordered", reordered)):
            misses = [detects(c) for c in inputs]
            result = dict(tasks=1, inputs=len(misses), first=int(bool(misses) and misses[0]), four=int(any(misses)))
            totals[kind, source].update(result)
            totals["total", source].update(result)
    for label, count in totals.items():
        print(*label, dict(count))

    with TemporaryDirectory() as tmp:
        omitted_field(Domain(Path(tmp) / "omission.sqlite3"))


def omitted_field(dm):
    """A check cannot recover an undisclosed exception if the only known input is a count."""
    text = "個数の2倍の点数。"
    doc = dm.source("初回に届いた資料", text)
    model = dict(purpose="点数", scope="発送", inputs=[dict(name="n", type="integer", min=0, meaning="個数")],
                 rules=[dict(id="r", claim=text, citations=[dict(source=doc["id"], quote=text)])],
                 sql="SELECT n*2 AS result, 'r' AS basis FROM job")
    tests = [dict(id=f"t{n}", input={"n": n}, expect=dict(result=n*2, basis="r")) for n in [1, 2]]
    dm.propose_model(base="new", model=model, tests=tests, answers=[], reason="初回資料を使用")
    pending = dm.review()
    options = pending["independent"]["suggestions"]
    require(options, "no_probes")
    for row in options:
        review = dm.review()
        inputs = row["input"]
        require(set(inputs) == {"n"}, "invented_input")
        require(dm.verify_example(review["version"], review["token"], inputs, 2*inputs["n"])["matched"],
                "unexpected_example_failure")
    review = dm.review()
    version = dm.adopt(review["version"], review["token"])["version"]
    # The later notice reveals that only urgent shipments need an extra point.
    def run(case):
        return dm.run_case(version=version, inputs={"n": 3}, case_id=case)
    ordinary, urgent = run("ordinary"), run("urgent")
    require(ordinary["output"]["result"] == 6 and urgent["output"]["result"] != 7, "unexpected_result")
    ref = dm.source("受付", "急ぎの発送だけ実績は7点。", "user")
    issue = dm.report_error(run=urgent["id"], source=ref["id"], quote="実績は7点", question="急ぎの時の扱いは？")
    require(run("urgent")["status"] == "held" and run("ordinary")["output"]["result"] == 6,
            "dispute_not_scoped")
    print("missing field:", len(options), "checks passed, missed exception, only disputed case paused")

    # A disclosed, scripted repair. The missing attribute is added only after actual confirmation.
    evidence = "急ぎの場合は個数の2倍に1点加算。通常は加算なし。区分不明は保留。初回の試験はすべて通常。"
    source = dm.source("担当者が確認した条件", evidence)
    ref = dict(source=source["id"], quote=evidence)
    edited = dict(model, inputs=model["inputs"] + [dict(name="urgent", type="boolean", meaning="急ぎ")],
                  rules=[dict(id="r", claim="急ぎなら1点加算", citations=model["rules"][0]["citations"] + [ref])],
                  sql="SELECT n*2 + urgent AS result, 'r' AS basis FROM job")
    changes = [dict(t, input=dict(t["input"], urgent=False), why="通常と確認", **ref) for t in tests]
    fresh = [dict(id=f"t{n}", input=dict(n=3, urgent=b), expect=dict(result=6+int(b), basis="r"))
             for n, b in [(3, True), (4, False)]]
    candidate = dm.propose_model(base=version, model=edited, tests=fresh, changes=changes,
                                 resolutions=[dict(issue=issue["id"], test="t3", cause="exception", **ref)],
                                 answers=[], reason="指摘後に確認した発送区分を追加")
    review = dm.review()
    require(candidate["status"] == "candidate" and len(review["independent"]["failed"]) == len(options),
            "old_inputs_should_require_review")
    for key in review["independent"]["failed"]:
        dm.retire_example(key, "発送区分が欠けた旧検査を終了。通常と確認した新条件で照合する。")
    for inputs, expected in [({"n": 17, "urgent": False}, 34), ({"n": 17, "urgent": True}, 35),
                             ({"n": 17}, None)]:
        review = dm.review()
        require(dm.verify_example(review["version"], review["token"], inputs, expected)["matched"],
                "wrong_new_outcome")
    review = dm.review()
    version = dm.adopt(review["version"], review["token"])["version"]
    require(run("urgent")["status"] == "held", "missing_flag_not_held")
    for urgent_flag, expected in [(False, 6), (True, 7)]:
        result = dm.run_case(version=version, inputs=dict(n=3, urgent=urgent_flag))
        require(result["output"]["result"] == expected, "failed_repair")
    require(dm.history(urgent["id"])["data"]["output"]["result"] == 6, "history_rewritten")
    print("confirmed new field: ordinary=6 urgent=7 unspecified=held original=6")
