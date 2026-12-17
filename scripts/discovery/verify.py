"""Check the learner's claims and replay earlier examples before an operator reviews a change."""
from copy import deepcopy
import re

from .common import digest, encode, identifier, many, number, obj, require, text
from .engine import calculate, check_shape


def bind_detail_rows(arg, report):
    """Try one lossless column binding for a new, collection-only draft.

    Only the test envelope and declared column names are considered. Do not
    invent columns, move individual values, rewrite the calculation or alter
    expectations. An ambiguous or mixed set of examples is not repairable here.
    """
    if arg.get("base") != "new" or not report.get("failures"):
        return None
    model = arg["model"]
    if model.get("items") or not re.match(r"(?i)^\s*select\b", model["sql"]):
        return None
    failures = report["failures"]
    if len(failures) != len(arg["tests"]) or not all(
            f["actual"] == {"result": None, "reason": "unknown_input", "field": "items"} for f in failures):
        return None
    columns = {field["name"] for field in model["inputs"]}
    sizes = []
    for test in arg["tests"]:
        case = test["input"]
        if set(case) != {"items"} or not isinstance(case["items"], list):
            return None
        if not all(isinstance(row, dict) and set(row) == columns for row in case["items"]):
            return None
        sizes.append(len(case["items"]))
    if max(sizes) < 2:
        return None
    updated = deepcopy(arg)
    model = updated["model"]
    model["items"], model["inputs"] = model["inputs"], []
    model["sql"] = "WITH job AS (SELECT * FROM items)\n" + model["sql"]
    return updated


def cite(state, ref, *, after=None):
    """Locate a literal quote in the current evidence, never in another model's output."""
    source = text(ref["source"], "source", 32)
    quote = text(ref["quote"], "quote", 16000)
    doc = next((d for d in state["sources"] if d["id"] == source), None)
    require(doc, "unknown_or_withdrawn_source", source)
    if after:
        require(int(source[1:]) > int(after[1:]), "new_evidence_required", after)
    pos = doc["text"].find(quote)
    require(pos >= 0, "quote_not_found", source + " " + quote[:100])
    line = doc["text"].count("\n", 0, pos) + 1
    return {"source": source, "title": doc["title"], "kind": doc["kind"],
            "quote": quote, "line": line, "end_line": line + quote.count("\n"),
            "offset": pos, "unique": doc["text"].count(quote) == 1}


def question(state, arg):
    obj(arg, ("purpose", "concepts", "observations", "hypotheses", "witness", "question"))
    for name in ("purpose", "witness", "question"):
        text(arg[name], name, 1500)
    for name in ("concepts", "hypotheses"):
        values = [text(v, name, 1200) for v in many(arg[name], name, 2 if name == "hypotheses" else 1)]
        require(len(set(values)) == len(values), "duplicates", name)
    for ref in many(arg["observations"], "observations"):
        cite(state, obj(ref, ("source", "quote")))
    require(all(q["question"] != arg["question"] for q in state["questions"]), "already_asked")
    return arg


def _match_pending(state, entries, kind, key, citations):
    pending = {v["id"]: v for v in state[kind]}
    for ref in many(entries, kind, 0, 64):
        obj(ref, (key, "source", "quote"))
        name = identifier(ref[key], key)
        require(name in pending, "unknown_or_duplicate_" + key, name)
        # A discrepancy alone is an observation. Correcting a rule requires
        # follow-up evidence recorded after this question or dispute was opened.
        cite(state, ref, after=name)
        require(ref["source"] in citations, "missing_rule_evidence", ref["source"])
        del pending[name]
    require(not pending, "unresolved_" + kind, ", ".join(pending))


def _merge_tests(state, arg, citations):
    active = state["active"]
    tests = {t["id"]: deepcopy(t) for t in active["tests"]} if active else {}
    changed = {}
    for change in many(arg.get("changes", []), "changes", 0, 100):
        obj(change, ("id", "expect", "why", "source", "quote"), ("input",))
        name = identifier(change["id"], "change.id")
        require(name in tests and name not in changed, "unknown_or_duplicate_change", name)
        text(change["why"], "why", 1000)
        cite(state, change, after=active["id"])
        require(change["source"] in citations, "missing_rule_evidence", change["source"])
        changed[name] = deepcopy(tests[name])
        tests[name]["expect"] = change["expect"]
        if "input" in change:
            tests[name]["input"] = change["input"]
        require(encode(tests[name]) != encode(changed[name]), "unchanged_test", name)
    additions = many(arg["tests"], "tests", 2, 40)
    for test in additions:
        obj(test, ("id", "input", "expect"))
        name = identifier(test["id"], "test.id")
        require(name not in tests, "duplicate_test", name)
        tests[name] = test
    require(len(tests) <= 256, "too_many_tests")
    require(len({digest(t["input"]) for t in additions}) >= 2, "need_distinct_cases")
    return list(tests.values()), changed


def _assertion(actual, test):
    expected = obj(test["expect"], ("result", "basis"), ("reason",), field=test["id"])
    value = expected["result"]
    require(value is None or number(value) or type(value) is str, "invalid_expected_value", test["id"])
    result = {key: actual[key] for key in ("result", "basis", "reason", "field") if key in actual}
    return None if result == expected else {"id": test["id"], "expected": expected, "actual": result}


def _probe_missing(model, tests):
    """Exercise the model boundary with each required column removed in isolation."""
    cases = [t["input"] for t in tests]
    probes = []
    for spec in model["inputs"]:
        if not spec.get("optional"):
            probes.append((spec["name"], {k: v for k, v in cases[0].items() if k != spec["name"]}))
    if model.get("items"):
        row_case = next((case for case in cases if case["items"]), None)
        require(row_case, "need_non_empty_items_test")
        probes.append(("items", {k: v for k, v in cases[0].items() if k != "items"}))
        for spec in model["items"]:
            if not spec.get("optional"):
                case = deepcopy(row_case)
                del case["items"][0][spec["name"]]
                probes.append(("items[0]." + spec["name"], case))
    for name, case in probes:
        require(calculate(model, case) == {"result": None, "reason": "missing_input", "field": name},
                "missing_input_not_held", name)
    return [name for name, _ in probes]


def validate(state, arg):
    obj(arg, ("base", "reason", "model", "answers", "tests"), ("changes", "resolutions"))
    active = state["active"]
    require(arg["base"] == (active["id"] if active else "new"), "stale_base")
    text(arg["reason"], "reason", 2000)
    model = arg["model"]
    check_shape(model)
    sources = set()
    for rule in model["rules"]:
        for ref in rule["citations"]:
            cite(state, obj(ref, ("source", "quote")))
            sources.add(ref["source"])
    _match_pending(state, arg["answers"], "questions", "question", sources)
    _match_pending(state, arg.get("resolutions", []), "issues", "issue", sources)
    tests, changed = _merge_tests(state, arg, sources)
    covered, failures, outcomes = set(), [], {}
    for test in tests:
        case = test["input"]
        actual = calculate(model, case)
        failure = _assertion(actual, test)
        if failure:
            failures.append(failure)
        else:
            covered.update(actual["basis"].split(","))
            outcomes[digest(case)] = actual["result"]
    report = {"passed": False, "new": len(arg["tests"]), "replayed": len(tests) - len(arg["tests"]),
              "replaced": changed, "failures": failures, "evidence": sorted(sources)}
    if failures:
        return report
    require(any(v is not None for v in outcomes.values()), "no_decisive_case")
    missing = {rule["id"] for rule in model["rules"]} - covered
    require(not missing, "unexercised_rules", ", ".join(sorted(missing)))
    for issue in state["issues"]:
        require(digest(issue["input"]) in outcomes, "counterexample_test_required", issue["id"])
    report.update(passed=True, tests=tests, missing_checked=_probe_missing(model, tests))
    return report
