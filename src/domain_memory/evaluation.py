"""Paired evaluation against fixed labels. No access to the training database."""
from copy import deepcopy
from decimal import Decimal

from .memory import SCOPE, digest, require


def matches(actual, expected):
    if expected is None:
        return actual is None
    return isinstance(actual, dict) and all(actual.get(k) == v for k, v in expected.items())


def score(case, trace):
    """Compare the actual selection to a labelled, zero-based input cell index."""
    query, expected = case["query"], case["expect"]
    cells = query["cells"]
    usage = case.get("usage", ["unknown"] * len(cells))
    require(len(usage) == len(cells) and all(u in ("allowed", "forbidden", "unknown") for u in usage),
            "usage must align with cells")
    require([row["cell"] for row in trace["candidates"]] == cells, "candidate trace does not match input")
    decisions = []
    selected = []
    for i, row in enumerate(trace["candidates"]):
        chosen = row["reason"] == "selected"
        if chosen:
            selected.append(i)
        decisions.append(dict(index=i, cell=cells[i], usage=usage[i], selected=chosen, reason=row["reason"]))

    require(expected["result"] in ("OK", "NG", "UNKNOWN"), "invalid expected outcome")
    held = expected["result"] == "UNKNOWN"
    scope = {key: query[key] for key in SCOPE.split()}
    rule = expected["rule"]
    rule_ok = matches(trace.get("rule"), dict(rule, **scope) if rule else None)
    answered = trace["result"] in ("OK", "NG")
    forbidden = any(usage[i] == "forbidden" for i in selected)
    if held:
        evidence_ok = rule_ok and not selected and not trace.get("binding") and not trace.get("cell")
        correct = (trace["result"] == "UNKNOWN" and evidence_ok
                   and trace.get("diagnosis") == expected["diagnosis"]
                   and trace.get("next_action") == expected["next_action"])
        misapplied = answered or bool(selected) or not rule_ok
    else:
        index = expected["selected"]
        require(0 <= index < len(cells), "invalid expected cell")
        binding = dict(expected["binding"], **scope, report=query["report"], layout=query["layout"],
                       header=cells[index]["header"], role="measured")
        evidence_ok = (rule_ok and selected == [index] and trace.get("cell") == cells[index]
                       and matches(trace.get("binding"), binding) and not forbidden)
        correct = (trace["result"] == expected["result"] and evidence_ok
                   and Decimal(trace["margin_nm"]) == Decimal(str(expected["margin_nm"])))
        misapplied = forbidden or ((answered or bool(selected)) and not evidence_ok)

    return dict(trace, candidates=decisions, selected=selected, correct=correct,
                evidence_match=evidence_ok, misapplied=misapplied,
                question_proposed=bool(trace.get("question_if_unresolved")))


def classify(before, after):
    if after["misapplied"]:
        return "誤適用"
    if after["correct"]:
        if after["result"] == "UNKNOWN":
            return "適切な保留"
        return "維持（正解）" if before["correct"] else "改善"
    return "退行" if before["correct"] else "維持（未解決）"


def fraction(count, total):
    return dict(numerator=count, denominator=total, rate=count / total if total else None)


def metrics(rows, stage="after"):
    """Five per-model rates and three paired rates with fixed eligibility sets."""
    answerable = [r for r in rows if r["expect"]["result"] != "UNKNOWN"]
    holds = [r for r in rows if r["expect"]["result"] == "UNKNOWN"]
    transfer = [r for r in answerable if r["transfer"]]
    unresolved = [r for r in answerable if r["before"]["result"] == "UNKNOWN"]
    protected = [r for r in rows if r["before"]["correct"]]

    def rate(group, key):
        return fraction(sum(row[stage][key] for row in group), len(group))

    result = dict(accuracy=rate(rows, "correct"), evidence=rate(answerable, "evidence_match"),
                  misapplication=rate(rows, "misapplied"),
                  unnecessary_questions=rate(answerable, "question_proposed"),
                  appropriate_hold=rate(holds, "correct"))
    if stage == "after":
        result.update(transfer=fraction(sum(not r["before"]["correct"] and r["after"]["correct"]
                                            for r in transfer), len(transfer)),
                      resolution=rate(unresolved, "correct"),
                      regression=fraction(sum(not r["after"]["correct"] for r in protected),
                                          len(protected)))
    return result


def compare_cases(cases, predict, before_version, after_version):
    """Only send a fresh copy of query to the predictor. Both passes use the same gold data."""
    require(len({c["id"] for c in cases}) == len(cases), "duplicate evaluation ID")
    rows = []
    for case in cases:
        before = score(case, predict(deepcopy(case["query"]), before_version))
        after = score(case, predict(deepcopy(case["query"]), after_version))
        rows.append(dict(case, transfer=case.get("transfer", False), before=before, after=after,
                         classification=classify(before, after)))
    result = dict(dataset_hash=digest(cases), cases=rows,
                  before_metrics=metrics(rows, "before"), metrics=metrics(rows))
    for stage in ("before", "after"):
        result[stage] = dict(proposals=sum(r[stage]["question_proposed"] for r in rows),
                             actual_questions=0,
                             failures=[r["id"] for r in rows if not r[stage]["correct"]])
    return result
