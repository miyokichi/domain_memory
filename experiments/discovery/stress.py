"""Additional synthetic checks after scoring. No claims about unseen real work."""
from itertools import product
import json
from pathlib import Path
from random import Random
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from experiments.discovery.inputs import REQUESTS, setup
from experiments.discovery.score import bags, destination, vouchers
from scripts.discovery.common import require
from scripts.discovery.demo import EXAMPLES
from scripts.discovery.domain import Domain
from scripts.discovery.engine import calculate
from scripts.discovery.learner import parse_action


def check_folio(domain):
    version = domain.inspect()["active"]["id"]
    versions = [record["id"] for record in domain.history()["events"] if record["type"] == "proposal"]
    require(versions[-1] == version and len(versions) == 2, "check_revisions")
    old, new = [domain.history(key)["data"]["arguments"]["model"] for key in versions]
    tested = changed = held = 0
    for persons, stock in product(range(41), (0, 1, 2, 7, 8, 9, 13, 19, 31, 40, 52, 80, 100)):
        for tags in sorted({0, 1, stock // 2, stock, stock+1}):
            inputs = {"attendance": persons, "shelf": stock, "tags": tags}
            a = calculate(old, inputs)["result"]
            b = calculate(new, inputs)["result"]
            before = bags(persons, stock, tags, False)[0]
            after = bags(persons, stock, tags, True)[0]
            require((a, b) == (before, after), "wrong_update", inputs)
            require(a == b or persons >= 20, "changed_outside_scope", inputs)
            tested += 1
            changed += int(a != b)
            held += int(b is None)
    return dict(distinct_inputs=tested, before_and_after=2*tested, revised_results=changed, held=held)


def check_route(domain):
    model = domain.inspect()["active"]["model"]
    tested = held = 0
    for place, slip, pub, obj in product(("館外", "館内", "国内", None), ("有", "無", None),
                                         ("公開", "非公開", None), ("原版", "複製", "見本", None)):
        inputs = {"material_type": obj, "destination": place, "publication": pub, "circulation_slip": slip}
        answer = calculate(model, inputs)["result"]
        require(answer == destination(place, slip, pub, obj)[0], "wrong_destination", inputs)
        tested += 1
        held += int(answer is None)
    return dict(distinct_inputs=tested, held=held)


def check_market(domain):
    model = domain.inspect()["active"]["model"]
    rng = Random(20261217)
    count = held = 0
    for n in range(500):
        rows = [(rng.randint(1, 30), rng.choice(("A", "B", "C")), rng.choice(("受取", "受取", "取消")))
                for _ in range(rng.randint(1, 12))]
        if n % 5 == 0:
            rows.append(rows[0])
        expected = vouchers(rows)[0]
        values = [{"box_count": v, "store_code": s, "action": a} for v, s, a in rows]
        output = calculate(model, {"items": values})
        require(output["result"] == expected, "wrong_total", rows)
        rng.shuffle(values)
        require(calculate(model, {"items": values}) == output, "order_sensitive", rows)
        count += 1
        held += int(expected is None)
    return dict(tables=count, shuffled=count, held=held)


def check_reuse(name, domain, trials):
    # Reuse bindings learned from the first form. Change only subsequent *input*
    # data, preserving headings. Check the result and the row origin of every case.
    original = next(t for t in trials if t["name"] == name + "_m")
    from experiments.discovery.reproduce import confirm_recorded
    batch = confirm_recorded(domain, name, domain.run_table(**parse_action(original["raw"])["arguments"]))
    template = (EXAMPLES / "incoming" / f"{name}.csv").read_text(encoding="utf-8").splitlines()
    columns = template[0]
    times = []
    total = 0
    for k in range(3):
        lines, expected = [columns], {}
        for j in range(50):
            label = f"batch-{k}-{j}"
            if name == "folio":
                n, count, tags = (j+2*k) % 42, (j*3+5*k) % 64, j % 10
                lines.append(f"{label},{n+7},{tags},{count},{n}")
                expected[label] = bags(n, count, tags)[0]
            elif name == "route":
                row = [("館内", "館外")[j%2], ("無", "有")[(j//2)%2],
                       ("公開", "非公開")[(j//4)%2], ("複製", "原版")[(j//8+k)%2]]
                lines.append(",".join([label, *row, "備考"]))
                expected[label] = destination(*row)[0]
            else:
                rows = [(j+1, "A", "受取"), (k+2, "A", "取消"), ((j%15)+1, "B", "受取")]
                lines.extend(f"{label},{amount},{store},{action}" for amount, store, action in rows)
                expected[label] = vouchers(rows)[0]
        source = domain.source(f"batch-{k}.csv", "\n".join(lines))["id"]
        start = perf_counter()
        result = domain.run_table(version=batch["binding"]["version"], source=source, reuse=batch["id"])
        times.append(perf_counter() - start)
        require({r["key"]: r["output"]["result"] for r in result["runs"]} == expected,
                "wrong_reuse", name)
        require(sorted(i for r in result["runs"] for i in r["rows"]) == list(range(2, len(lines)+1)),
                "missed_rows")
        total += len(expected)
    return dict(reused=total, llm_calls=0, median_ms_per_50=round(median(times)*1000, 1))


def main():
    trials = json.loads(Path(__file__).with_name("trials.json").read_text(encoding="utf-8"))
    checks = dict(folio=check_folio, route=check_route, market=check_market)
    for name in REQUESTS:
        with TemporaryDirectory() as temp:
            domain = Domain(Path(temp) / "study.db")
            setup(domain, name)
            print(name, checks[name](domain), check_reuse(name, domain, trials), flush=True)


if __name__ == "__main__":
    main()
