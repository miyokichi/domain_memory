"""Test competing interpretations before asking a person for one decision.

This uses the same restricted SELECT runtime as the final model. A winning
question cannot authorize a rule or an execution.
"""
from .common import digest, encode, many, obj, require
from .engine import calculate, check_shape, input_problem
from .independent import signature


def _models(arg, probe):
    alternatives = many(probe["sql"], "sql", 2, 5)
    require(len(alternatives) == len(arg["hypotheses"]), "one_select_per_hypothesis")
    models = []
    for sql in alternatives:
        model = {"purpose": arg["purpose"], "scope": "識別質問用の仮説",
                 "inputs": probe["inputs"], "items": probe.get("items", []),
                 "rules": [{"id": "h", "claim": "未確認", "citations": arg["observations"][:1]}],
                 "sql": sql}
        check_shape(model)
        models.append(model)
    return models


def _describe(probe, case):
    def row(fields, values):
        return "、".join(f"{f['meaning']} {values.get(f['name']) if values.get(f['name']) is not None else '未記載'}"
                         + (f.get("unit", "") if values.get(f["name"]) is not None else "") for f in fields)
    parts = [row(probe["inputs"], case)] if probe["inputs"] else []
    if "items" in case:
        parts.append(f"明細{len(case['items'])}件")
        parts.extend(row(probe["items"], r) for r in case["items"])
    return "、".join(parts)


def compare(arg, known):
    probe = obj(arg["probe"], ("inputs", "sql", "cases"), ("items", "observed"))
    models = _models(arg, probe)
    seen, ranked = set(), []
    for observation in known:
        case = observation["input"]
        require(not input_problem(models[0], case), "invalid_observed_input")
        seen.add(signature(case))
        for index, model in enumerate(models, 1):
            require(calculate(model, case)["result"] == observation["result"],
                    "contradicts_observation", str(index))
    for case in many(probe["cases"], "cases", 1, 12):
        require(not input_problem(models[0], case), "invalid_probe_input")
        fingerprint = signature(case)
        if fingerprint in seen:
            continue
        seen.add(fingerprint)
        values = [calculate(model, case)["result"] for model in models]
        pairs = sum(1 for i, value in enumerate(values) for other in values[:i] if other != value)
        if pairs:
            ranked.append({"input": case, "outcomes": values, "different_pairs": pairs})
    require(ranked, "indistinguishable_hypotheses",
            "既知例を除き、仮説の計算結果が分かれる入力が必要です")
    # With uniform priors this minimizes the expected remaining group size.
    winner = min(ranked, key=lambda r: (-r["different_pairs"], len(encode(r["input"]))))
    outcomes = "、".join(f"仮説{i}なら {v if v is not None else '保留'}"
                        for i, v in enumerate(winner["outcomes"], 1))
    message = _describe(probe, winner["input"]) + "。 " + outcomes
    require(len(message) <= 2000, "probe_too_long")
    n = len(models)
    return {"witness": message, "comparison": {**winner, "pairs": n * (n-1) // 2,
            "tested": len(probe["cases"]), "informative": len(ranked),
            "known": len(known), "signature": digest([signature(winner["input"]), sorted(arg["hypotheses"])])}}
