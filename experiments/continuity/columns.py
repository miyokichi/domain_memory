"""Stress the local suggestion after the five tables have already been disclosed."""
from collections import Counter
import csv
from io import StringIO
from pathlib import Path
from random import Random
import sys

from offline import ROOT, read
sys.path.insert(0, str(ROOT))
from scripts.discovery.selector import suggest

HERE = Path(__file__).resolve().parent


def variants(topic):
    data = read(HERE / "tables" / f"{topic}.json")
    model = read(HERE / "lessons" / f"{topic}.json")["proposal"]["model"]
    sheet = list(csv.reader(StringIO(data["incoming"]["table"])))
    groups = ["columns", "item_columns"]
    checked = {k: data["binding"].get(k, {}) for k in groups}
    key = data["binding"]["key"]
    expected = {"key": key, **checked}
    used = [key] + [value for k in groups for value in checked[k].values()]
    rng = Random(451)
    for _ in range(20):
        positions = rng.sample(range(len(sheet[0])), len(sheet[0]))
        rows = [[row[i] for i in positions] for row in sheet]
        yield "reordered", model, rows, expected
    for label in used:
        index = sheet[0].index(label)
        for prefix in ("前月の", "前回の", "以前の", "参考用の", "廃止済みの", "旧"):
            rows = [sheet[0][:], *sheet[1:]]
            rows[0][index] = prefix + label
            yield "obsolete_only", model, rows, None
        rows = [r[:] + [r[index]] for r in sheet]
        rows[0][index], rows[0][-1] = "北の" + label, "南の" + label
        yield "two_competing", model, rows, None
    for group, columns in zip(("inputs", "items"), groups):
        for field in model.get(group, []):
            name = field["name"]
            if field.get("unit") and name in checked[columns]:
                index = sheet[0].index(checked[columns][name])
                rows = [sheet[0][:], *sheet[1:]]
                rows[0][index] = field["meaning"] + "（別単位）"
                yield "unit_changed", model, rows, None


def evaluate():
    counts = Counter()
    for topic in "defij":
        for variant, model, rows, expected in variants(topic):
            info = {"model": model, "headers": rows[0], "version": "p1", "source": "s1", "header_row": 1,
                    "sample": [dict(zip(rows[0], row, strict=True)) for row in rows[1:4]]}
            draft = suggest(info)
            actual = draft["binding"]
            if draft["missing"]:
                outcome = "blocked" if expected is None else "missed"
            elif expected and all(actual.get(k, {}) == v for k, v in expected.items()):
                outcome = "correct"
            else:
                outcome = "unsafe_suggestion"
            counts[variant, outcome] += 1
    return counts


if __name__ == "__main__":
    data = evaluate()
    for (kind, result), count in sorted(data.items()):
        print(kind, result, count)
    if data != {("obsolete_only", "blocked"): 78, ("reordered", "correct"): 100,
                ("two_competing", "blocked"): 13, ("unit_changed", "blocked"): 2}:
        raise SystemExit(1)
