"""Post-scoring diagnostic, independent of the runtime and the proposed column bindings."""
from collections import Counter, defaultdict
import csv
from io import StringIO
import json

from score import read, reference, score, sha

# Align only the relevant business inputs. Do not include the case identifier,
# previous values, display order or the output of either method in the comparison.
COLUMNS = {
    "d": ("伝票番号", {"received": "当日受領数（枚）"}),
    "e": ("受付番号", {"object": "現品の備品", "tag": "識別札の色"}),
    "f": ("受付番号", {"kind": "現品の種類", "qty": "数量（巻）"}),
    "i": ("番号", {"tentative": "仮の対象個数数"}),
    "j": ("番号", {"col1": "入場種別", "col2": "展示エリア"}),
    "k": ("伝票番号", {"col1": "依頼数"}),
    "l": ("伝票番号", {"col1": "品物", "col2": "用途"}),
    "m": ("伝票番号", {"col1": "処理", "col2": "数（本）"}),
}


def token(case):
    def normalize(row):
        return {k: v for k, v in row.items() if v is not None and v != ""}
    record = normalize(case)
    if "items" in record:
        record["items"] = sorted([normalize(r) for r in record["items"]], key=sha)
    return json.dumps(record, sort_keys=True, ensure_ascii=False)


def actual_inputs(key, table):
    identifier, columns = COLUMNS[key]
    grouped = defaultdict(list)
    for row in csv.DictReader(StringIO(table)):
        values = {}
        for name, header in columns.items():
            raw = row[header]
            values[name] = int(raw) if raw.removeprefix("-").isdecimal() else raw
        grouped[row[identifier]].append(values)
    for case, rows in grouped.items():
        if key in "fm":
            yield case, token(dict(items=rows))
        else:
            one, = rows
            yield case, token(one)


def breakdown(key):
    initial = key in "defij"
    fixed = read("fixed.json")["tasks"] if initial else read("fields_fixed.json")
    filename = ("" if initial else "field_") + key + ".json"
    lesson, transfer, frozen = [read(group, filename) for group in ("lessons", "tables", "predictions")]
    for part, data in zip(("lesson", "transfer", "predictions"), (lesson, transfer, frozen), strict=True):
        if sha(data) != fixed[key][part]:
            raise ValueError("different trial")
    if initial:
        proposal, independent = lesson["proposal"], lesson["checks"]
        table = transfer["incoming"]["table"]
        methods = {k: frozen[k]["result"]["predictions"] for k in ("a", "b", "m")}
        methods["b1"] = read("predictions", "single.json")[key]
    else:
        approval = lesson["approval"]
        proposal = lesson["steps"][approval["stage"]]["arguments"]
        independent = approval["examples"]
        table = transfer["incoming"]
        methods = {"m": frozen["rows"]}
    known = {token(t["input"]) for t in proposal["tests"] + independent}
    comparison = dict(actual_inputs(key, table))
    gold = reference(key, table)
    if len(gold) != 12 or comparison.keys() != gold.keys():
        raise ValueError("missing case")
    groups = defaultdict(dict)
    for case, inputs in comparison.items():
        group = "seen" if inputs in known else "different"
        groups[group][case] = gold[case]
    for group, answers in groups.items():
        for method, rows in methods.items():
            tally = score(answers, [r for r in rows if r["key"] in answers])
            if method == "m":
                print(key, group, dict(tally), "distinct", len({comparison[c] for c in answers}))
            yield (group, method), tally


def run():
    if sha(read("predictions", "single.json")) != read("single_sha256.json"):
        raise ValueError("changed single-case forecasts")
    for keys in ("def", "ij", "klm"):
        totals = defaultdict(Counter)
        for key in keys:
            for label, counter in breakdown(key):
                totals[label].update(counter)
        for (group, method), counter in sorted(totals.items()):
            print(keys, group, method, dict(counter))
    from repeat_cases import GROUPS, cases
    lesson = read("lessons", "d.json")
    known = {token(t["input"]) for t in lesson["proposal"]["tests"] + lesson["checks"]}
    occurrences = Counter(c for i in range(GROUPS) for _, c in actual_inputs("d", cases(i)))
    print("repeated d", "rows", sum(occurrences.values()), "distinct", len(occurrences),
          "different from tests", sum(n for c, n in occurrences.items() if c not in known))


if __name__ == "__main__":
    run()
