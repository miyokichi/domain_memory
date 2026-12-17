"""Controlled defect injection. Seal suggestions before scoring. Synthetic, not a formation test."""
from argparse import ArgumentParser
from datetime import date, timedelta
from itertools import product
from pathlib import Path
from random import Random
import sys

from offline import ROOT, read, write_once

sys.path.insert(0, str(ROOT))
from scripts.discovery.challenges import examples
from scripts.discovery.common import digest, require
from scripts.discovery.engine import input_problem
from scripts.discovery.independent import signature

HERE = Path(__file__).resolve().parent
FROZEN = HERE / "probes_fixed.json"
KINDS = ("integer", "date", "pair", "items")


def dataset(rng, kind):
    if kind == "integer":
        field = dict(name="n", meaning="受領数", type="integer", min=0, max=100)
        threshold = rng.randrange(12, 88)
        text = f"受領数が{threshold}以上のときは加点する。"
        return [field], text, [dict(n=v) for v in range(101)], threshold
    if kind == "date":
        field = dict(name="day", meaning="実施日", type="date")
        days = [(date(2027, 1, 1) + timedelta(days=i)).isoformat() for i in range(365)]
        threshold = days[rng.randrange(1, 364)]
        text = f"{threshold}以降の実施分に加点する。"
        # Include the day on either side of both public examples.
        days[1:1] = ["2026-12-31", "2028-01-01"]
        return [field], text, [dict(day=v) for v in days], threshold
    if kind == "pair":
        first = dict(name="kind", meaning="品目", type="text", choices=["旗", "傘", "模型"])
        second = dict(name="city", meaning="届け先", type="text", choices=["東", "西", "南"])
        rows = [dict(kind=i, city=j) for i, j in product(first["choices"], second["choices"])]
        target = rows[rng.randrange(1, len(rows)-1)]
        text = f"旗・傘・模型を東・西・南へ届ける。{target['kind']}を{target['city']}へ届けるときだけ加点。"
        return [first, second], text, rows, target
    field = dict(name="qty", meaning="数量", type="integer", min=1, max=5)
    # The first and last rows are both single-line cases. The unit of a cap
    # cannot be distinguished from those alone.
    universe = [dict(items=[dict(qty=n) for n in ns]) for size in range(1, 4)
                for ns in product(range(1, 6), repeat=size)]
    universe.append(universe.pop(4))
    threshold = rng.randrange(3, 10)
    text = f"全明細の数量の合計に対し上限{threshold}を1回だけ適用する。"
    return [field], text, universe, threshold


def trials():
    rng = Random(20261217)
    for kind in KINDS:
        for n in range(25):
            fields, text, universe, parameter = dataset(rng, kind)
            model = dict(purpose="試算", scope="合成", inputs=fields,
                         rules=[dict(id="r", claim=text, citations=[dict(source="s1", quote=text)])])
            if kind == "items":
                model.update(inputs=[], items=fields, min_items=1)
            tests = [dict(input=universe[i]) for i in (0, -1)]
            unused = {signature(c): c for c in universe[1:-1]}
            controls = rng.sample(list(unused.values()), 4)
            suggestions = [p["input"] for p in examples(model, tests, [], limit=4)]
            for c in suggestions:
                require(signature(c) in unused and not input_problem(model, c), "unsupported_input")
            require(len({signature(c) for c in suggestions}) == len(suggestions), "duplicate_probe")
            record = dict(id=kind + str(n), kind=kind, model=model, public=[t["input"] for t in tests],
                          options=suggestions, controls=controls)
            yield record, parameter


def run(seal):
    trials_fixed = list(trials())
    manifests = {row["id"]: digest(row) for row, _ in trials_fixed}
    if seal:
        write_once(FROZEN, manifests)
        print(len(manifests), digest(manifests))
        return
    require(read(FROZEN) == manifests and len(manifests) == 100, "different_probes")
    from probes_score import score
    score(trials_fixed)


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--seal", action="store_true")
    run(parser.parse_args().seal)
