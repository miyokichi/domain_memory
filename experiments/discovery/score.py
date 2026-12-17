"""Independent scorer, written after the prediction commit. Does not load a learner or its SQL."""
from collections import Counter, defaultdict
import csv
from hashlib import sha256
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
FORMS = HERE.parents[1] / "examples/discovery/incoming"
FROZEN = "6c81c081644d9d1a4c0884c4bed85e129ad6725a826c344632bed9d163b97db5"


def read(name):
    with (FORMS / f"{name}.csv").open(encoding="utf-8-sig", newline="") as f:
        return list(csv.reader(f))[1:]


def bags(people, stock, saved, revised=True):
    if people is None or stock is None or saved is None or min(people, stock, saved) < 0:
        return None, set()
    if saved > stock:
        return None, {"s3"}
    required = people + people
    if revised and people >= 20:
        required += 4
    total, packs = stock - saved, 0
    while total < required:
        total += 8
        packs += 1
    return packs, {"s1", "s3", "s10"} if revised else {"s1", "s3"}


def destination(place, slip, publication, material):
    if (place not in {"館内", "館外"} or slip not in {"有", "無"}
            or publication not in {"公開", "非公開"} or material not in {"原版", "複製"}):
        return None, set()
    route = {
        ("館内", "原版"): "閲覧係", ("館内", "複製"): "閲覧係",
        ("館外", "複製"): "発送係", ("館外", "原版"): {"有": "巡回担当", "無": "保存室"}[slip]
    }
    return ("権利係" if publication == "非公開" else route[place, material]), {"s1"}


def vouchers(rows):
    counts = Counter()
    for amount, store, action in rows:
        if amount is None or amount < 1 or not store or action not in ("受取", "取消"):
            return None, set()
        if action == "受取":
            counts[store] += amount
        else:
            counts[store] -= amount
    if any(c < 0 for c in counts.values()):
        return None, {"s1"}
    tickets = sum(q >= threshold for q in counts.values() for threshold in (5, 10, 15))
    return tickets, {"s1"}


def expected(name):
    cases = {}
    if name == "folio":
        for key, _, tags, shelf, visitors in read(name):
            cases[key] = bags(*(int(v) if v else None for v in (visitors, shelf, tags)))
    elif name == "route":
        for key, place, slip, pub, material, _ in read(name):
            cases[key] = destination(place, slip, pub, material)
    elif name == "market":
        days = defaultdict(list)
        for day, count, store, action in read(name):
            days[day].append((int(count) if count else None, store, action))
        for day, rows in days.items():
            cases[day] = vouchers(rows)
    else:
        raise ValueError(name)
    return cases


def metrics(rows, cases):
    by_id = defaultdict(list)
    for entry in rows:
        by_id[entry["key"]].append(entry)
    errors = {}
    counts = Counter(total=len(cases), extra=len(by_id.keys() - cases.keys()))
    for key, (value, sources) in cases.items():
        hold = value is None
        counts["holds" if hold else "decisions"] += 1
        counts["needs_citation"] += int(bool(sources))
        matches = by_id.get(key, [])
        if len(matches) != 1 or "result" not in matches[0] or matches[0].get("status") == "error":
            counts["invalid"] += 1
            errors[key] = "invalid"
            continue
        row = matches[0]
        result = row["result"]
        if type(value) is type(result) and value == result:
            counts["correct"] += 1
            counts["held_correctly" if hold else "decided_correctly"] += 1
            if sources and sources <= set(row.get("sources", [])):
                counts["correct_and_cited"] += 1
        else:
            counts["false_decision" if hold else "missed" if result is None else "wrong"] += 1
            errors[key] = [result, value]
        if result is not None and not row.get("sources"):
            counts["unattributed"] += 1
    return counts, errors


def frozen():
    data = json.loads((HERE / "predictions.json").read_text(encoding="utf-8"))
    raw = json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    if sha256(raw.encode()).hexdigest() != FROZEN:
        raise ValueError("Unfrozen predictions")
    return data["predictions"]


def main():
    predictions = frozen()
    # L14..L19 are new form rows with exactly the input combinations already in the six
    # development checks in the routing proposal. Report their results separately.
    repeats = {f"L{n:02d}" for n in range(14, 20)}
    for mode in ("a", "b", "m"):
        total = Counter()
        fresh = Counter()
        for name in ("folio", "route", "market"):
            cases = expected(name)
            rows = predictions[f"{name}_{mode}"]
            counts, errors = metrics(rows, cases)
            total.update(counts)
            new, _ = metrics([row for row in rows if row["key"] not in repeats],
                             {k: v for k, v in cases.items() if k not in repeats})
            fresh.update(new)
            print(mode, name, f"{counts['correct']}/{counts['total']}", errors)
        print(mode, "all", dict(total))
        print(mode, "excluding known combinations", dict(fresh))

    trials = json.loads((HERE / "trials.json").read_text(encoding="utf-8"))
    for group, values in (("formation", trials[:10]), ("m", trials[10:13]),
                          ("a", trials[13:16]), ("b", trials[16:19])):
        seconds = round(sum(t["seconds"] for t in values), 3)
        usage = Counter()
        for t in values:
            usage.update(t.get("usage", {}))
        print(group, len(values), "attempts,", seconds, "s,", dict(usage))


if __name__ == "__main__":
    main()
