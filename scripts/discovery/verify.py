"""Check the learner's claims and replay earlier examples before an operator reviews a change."""
from copy import deepcopy
import re

from .common import digest, encode, identifier, many, number, obj, require, text
from .engine import calculate, check_shape
from .grounding import check_choices
from .hypotheses import compare
from .independent import covered_table, signature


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
    obj(arg, ("purpose", "concepts", "observations", "question"), ("hypotheses", "witness", "probe", "missing"))
    for name in ("purpose", "question"):
        text(arg[name], name, 1500)
    if "missing" in arg:
        text(arg["missing"], "missing", 1200)
        require(not {"probe", "witness", "hypotheses"}.intersection(arg), "mixed_question")
    for name in (("concepts",) if "missing" in arg else ("concepts", "hypotheses")):
        values = [text(v, name, 1200) for v in many(arg.get(name), name, 2 if name == "hypotheses" else 1)]
        require(len(set(values)) == len(values), "duplicates", name)
    for i, ref in enumerate(many(arg["observations"], "observations")):
        cite(state, obj(ref, ("source", "quote"), field=f"observations[{i}]"))
    require(all(q["question"].strip() != arg["question"].strip() for q in state["questions"]), "already_asked")
    if "missing" in arg:
        require(all(q.get("missing") != arg["missing"] for q in state["questions"]), "already_asked")
        return arg
    if "probe" not in arg:
        text(arg.get("witness"), "witness", 1500)
        return arg
    require(isinstance(arg["probe"], dict) and len(encode(arg)) <= 96000, "invalid_probe")
    known = many(arg["probe"].get("observed", []), "observed", 0, 8)
    for case in known:
        obj(case, ("input", "result", "source", "quote"))
        cite(state, case)
        v = case["result"]
        require(v is None or type(v) is str or number(v), "invalid_expected_value")
    result = compare(arg, known)
    require(all(q.get("comparison", {}).get("signature") != result["comparison"]["signature"]
                for q in state["questions"]), "already_asked")
    return {**arg, **result}


def _match_pending(state, entries, kind, key, citations):
    pending = {v["id"]: v for v in state[kind]}
    for ref in many(entries, kind, 0, 64):
        obj(ref, (key, "source", "quote"), ("test", "cause") if key == "issue" else ("test",))
        name = identifier(ref[key], key)
        require(name in pending, "unknown_or_duplicate_" + key, name)
        # A discrepancy alone is an observation. Correcting a rule requires
        # follow-up evidence recorded after this question or dispute was opened.
        cite(state, ref, after=pending[name].get("reopened", name))
        require(ref["source"] in citations, "missing_rule_evidence", ref["source"])
        if key == "issue":
            if "cause" in ref:
                require(ref["cause"] in ("exception", "revision", "interpretation"), "invalid_resolution")
            if pending[name].get("category") == "input":
                require("cause" in ref, "use_input_correction")
        del pending[name]
    require(not pending, "unresolved_" + kind, ", ".join(pending))


def _extends(original, proposed):
    """A new fact may fill a gap. It must never replace an observed input."""
    if original is None or (isinstance(original, str) and not original.strip()):
        return True
    if isinstance(original, dict):
        return isinstance(proposed, dict) and all(
            name in proposed and _extends(value, proposed[name]) for name, value in original.items())
    if isinstance(original, list):
        return (isinstance(proposed, list) and len(original) == len(proposed) and
                all(_extends(a, b) for a, b in zip(original, proposed)))
    return encode(original) == encode(proposed)


def _check_counterexamples(state, arg, tests):
    linked = {t["id"]: t["input"] for t in tests}
    answers = {a["question"]: a for a in arg["answers"]}
    for q in state["questions"]:
        if "comparison" not in q:
            continue
        witness = q["comparison"]["input"]
        answer = answers[q["id"]]
        selected = answer.get("test")
        if selected is not None:
            identifier(selected, "test")
            require(selected in linked and _extends(witness, linked[selected]),
                    "witness_input_changed", selected)
        else:
            require(any(signature(witness) == signature(case) for case in linked.values()),
                    "witness_test_required", q["id"])
    resolutions = {r["issue"]: r for r in arg.get("resolutions", [])}
    for issue in state["issues"]:
        ref = resolutions[issue["id"]]
        if "test" in ref:
            test = identifier(ref["test"], "test")
            require(test in linked and _extends(issue["input"], linked[test]),
                    "counterexample_input_changed", test)
        else:
            require(any(digest(case) == digest(issue["input"]) for case in linked.values()),
                    "counterexample_test_required", issue["id"])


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
    additions = many(arg["tests"], "tests", 0, 40)
    replayed = list(tests.values())
    for test in additions:
        obj(test, ("id", "input", "expect"))
        name = identifier(test["id"], "test.id")
        require(name not in tests, "duplicate_test", name)
        tests[name] = test
    require(len(tests) <= 256, "too_many_tests")
    new_inputs = {digest(t["input"]) for t in additions}
    require(len(new_inputs) == len(additions), "need_distinct_cases")
    require(len(additions) >= 2 or covered_table(arg["model"], tests.values()),
            "invalid_list", "tests (2..40) または列挙可能な全入力を網羅する試験")
    require(not any(digest(t["input"]) in new_inputs for t in replayed), "repeated_old_case")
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
    checked = [name for name, _ in probes]
    if model.get("min_items"):
        below = dict(row_case, items=row_case["items"][:model["min_items"] - 1])
        require(calculate(model, below) == {"result": None, "reason": "insufficient_items", "field": "items"},
                "missing_input_not_held", "min_items")
        checked.append("min_items")
    return checked


def validate(state, arg):
    obj(arg, ("base", "reason", "model", "answers", "tests"), ("changes", "resolutions"))
    active = state["active"]
    require(arg["base"] == (active["id"] if active else "new"), "stale_base")
    text(arg["reason"], "reason", 2000)
    model = arg["model"]
    check_shape(model)
    sources = set()
    for rule in model["rules"] + model.get("concepts", []):
        for ref in rule["citations"]:
            cite(state, obj(ref, ("source", "quote")))
            sources.add(ref["source"])
    check_choices(state, model)
    if active:
        previous = {c["field"]: c for c in active["model"].get("concepts", [])}
        current = {c["field"]: c for c in model.get("concepts", [])}
        for name, old in previous.items():
            if name not in current or digest(current[name]) != digest(old):
                require(any(int(s[1:]) > int(active["id"][1:]) for s in sources),
                        "concept_change_requires_evidence", name)
    for revision in state.get("revisions", []):
        require(revision["source"] in sources, "unaddressed_revision", revision["source"])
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
    _check_counterexamples(state, arg, tests)
    report.update(passed=True, tests=tests, missing_checked=_probe_missing(model, tests))
    return report
