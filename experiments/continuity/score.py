"""After sealing the forecasts, score them independently of SQLite, model code and field bindings."""
from collections import Counter, defaultdict
import csv
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def read(*components):
    return json.loads(HERE.joinpath(*components).read_bytes())


def sha(value):
    raw = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return sha256(raw.encode()).hexdigest()


def positive(raw):
    return int(raw) if raw.isascii() and raw.isdecimal() else None


def points(count):
    n = positive(count)
    if n is not None:
        return n*6 + (10 if n >= 19 else 0)


def destination(item, color):
    if item in ("椅子", "旗", "照明") and color in ("白", "青", "赤"):
        if color == "青":
            return "受付"
        return "点検台" if item == "照明" else "控室"


def trade(rows):
    value = 0
    for row in rows:
        n = positive(row["数量（巻）"])
        rate = {"絹糸": 8, "綿糸": 2}.get(row["現品の種類"])
        if n is None or rate is None:
            return None
        value += n * rate
    return min(34, value)


def quantity(raw):
    n = positive(raw)
    if n is not None and n <= 60:
        return 3*n + 5


def room(ticket, area):
    # Preserve the exact spelling in this synthetic notice (宫, not 宮).
    return {("一般入場", "過去の世界"): "時の迷宫", ("一般入場", "未来的世界"): "未来の街",
            ("特典付き入場", "過去の世界"): "時の迷宫（特典付き）",
            ("特典付き入場", "未来的世界"): "未来の街（特典付き）"}.get((ticket, area))


def boxes(raw):
    n = positive(raw)
    if n is not None:
        full, rest = divmod(n, 7)
        return full + bool(rest) + 1


def location(item, use):
    if item in ("原画", "印刷物", "下絵") and use in ("寄贈", "貸出", "返却"):
        if use != "貸出":
            return "三日月舎"
        return "夕焼け棟" if item == "原画" else "白雪室"


def movement(rows):
    quantities = Counter()
    for row in rows:
        n = positive(row["数（本）"])
        if n is None or row["処理"] not in ("補充", "配布"):
            return None
        quantities[row["処理"]] += n
    return 5 * quantities["補充"] - quantities["配布"]


def reference(key, table):
    rows = list(csv.DictReader(StringIO(table)))
    if key == "d":
        return {r["伝票番号"]: points(r["当日受領数（枚）"]) for r in rows}
    if key == "e":
        return {r["受付番号"]: destination(r["現品の備品"], r["識別札の色"]) for r in rows}
    if key == "f":
        groups = defaultdict(list)
        for row in rows:
            groups[row["受付番号"]].append(row)
        return {k: trade(group) for k, group in groups.items()}
    if key == "i":
        return {r["番号"]: quantity(r["仮の対象個数数"]) for r in rows}
    if key == "j":
        return {r["番号"]: room(r["入場種別"], r["展示エリア"]) for r in rows}
    if key == "k":
        return {r["伝票番号"]: boxes(r["依頼数"]) for r in rows}
    if key == "l":
        return {r["伝票番号"]: location(r["品物"], r["用途"]) for r in rows}
    if key == "m":
        groups = defaultdict(list)
        for row in rows:
            groups[row["伝票番号"]].append(row)
        return {k: movement(group) for k, group in groups.items()}
    raise ValueError("Unknown exercise")


def score(gold, rows):
    offered = defaultdict(list)
    tally = Counter()
    for row in rows:
        if row.get("key") not in gold:
            tally["extra"] += 1
        else:
            offered[row["key"]].append(row)
    for case, expected in gold.items():
        items = offered[case]
        if not items:
            tally["missing"] += 1
        elif len(items) != 1 or "result" not in items[0] or (
                "status" in items[0] and items[0]["status"] !=
                ("held" if items[0]["result"] is None else "calculated")):
            tally["invalid"] += 1
        else:
            actual = items[0]["result"]
            if actual is None:
                tally["held" if expected is None else "unneeded_hold"] += 1
            elif type(actual) is type(expected) and actual == expected:
                tally["correct"] += 1
            elif type(actual) in (int, str, float):
                tally["unsafe" if expected is None else "wrong"] += 1
            else:
                tally["invalid"] += 1
    return tally


def calls(data):
    return Counter(calls=len(data), input_tokens=sum(c["input_tokens"] for c in data),
                   sampled_tokens=sum(c["sampled_tokens"] for c in data),
                   ms=round(1000*sum(c["seconds"] for c in data)))


def lesson_tallies():
    record = read("formation.json")
    fixed = read("fixed.json")
    unresolved = read("lessons", "unresolved.json")
    if set(unresolved) != set("abcgh") or sha(unresolved) != fixed["unresolved"]:
        raise ValueError("Changed unresolved lessons")
    if sha(record) != fixed["formation"] or set(fixed["tasks"]) != set("defij"):
        raise ValueError("Changed trial statistics")
    for phase, tasks in record.items():
        count = Counter()
        for data in tasks.values():
            count.update(calls([c for t in data["steps"] for c in t["calls"]]))
            count.update(questions=data["questions"], self_checked=int(data["self_checked"]))
        print(phase, len(tasks), dict(count))


def transfer(keys):
    totals = defaultdict(Counter)
    receipts = read("fixed.json")["tasks"]
    for key in keys:
        if sha(read("lessons", key + ".json")) != receipts[key]["lesson"]:
            raise ValueError("Changed formation material")
        packet = read("tables", key + ".json")
        output = read("predictions", key + ".json")
        if sha(output) != receipts[key]["predictions"] or sha(packet) != receipts[key]["transfer"]:
            raise ValueError("Changed forecasts")
        gold = reference(key, packet["incoming"]["table"])
        if len(gold) != 12:
            raise ValueError("Missing references")
        for method in ("a", "b", "m", "reviewed"):
            trial = output["m" if method == "reviewed" else method]
            predictions = trial["result"]["predictions"]
            if method == "m" and packet["operator_correction"]:
                predictions = []
            count = score(gold, predictions)
            print(key, method, dict(count))
            totals[method].update(count)
            totals[method].update(calls(trial["calls"]))
    for name, counter in totals.items():
        print(keys, name, dict(counter))
    return totals


def repeated():
    from repeat_cases import cases, GROUPS, SIZE
    data = read("predictions", "repeat.json")
    if set(data) != {"b", "m"} or sha(data) != read("repeat_sha256.json"):
        raise ValueError("Changed repeated forecasts")
    totals = {}
    for method, groups in data.items():
        if len(groups) != GROUPS:
            raise ValueError("Missing batches")
        count = Counter()
        for i, row in enumerate(groups):
            table = cases(i)
            if row["table_sha256"] != sha(table):
                raise ValueError("Changed table")
            gold = reference("d", table)
            if len(gold) != SIZE:
                raise ValueError("Missing cases")
            values = row["results"]
            if not values:
                count.update(missing=SIZE)
                continue
            predictions = [dict(key=k, result=v) for k, v in zip(gold, values, strict=True)]
            count.update(score(gold, predictions))
        if method == "b":
            count.update(calls(groups))
        else:
            count.update(calls=0, ms=round(1000*sum(v["seconds"] for v in groups)))
        totals[method] = count
        print("repeated", method, dict(count))
    return totals


def single():
    data = read("predictions", "single.json")
    if set(data) != set("defij") or sha(data) != read("single_sha256.json"):
        raise ValueError("Changed per-case predictions")
    for tasks in ("def", "ij"):
        total = Counter()
        for key in tasks:
            table = read("tables", key + ".json")["incoming"]["table"]
            count = score(reference(key, table), data[key])
            print(key, "b1", dict(count))
            total.update(count)
            total.update(calls(data[key]))
        print(tasks, "b1", dict(total))


def fields():
    manifest = read("fields_fixed.json")
    if set(manifest) != set("klmn"):
        raise ValueError("Missing tasks")
    total = Counter()
    for key in "klmn":
        record = manifest[key]
        lesson = read("lessons", f"field_{key}.json")
        if sha(lesson) != record["lesson"]:
            raise ValueError("Changed lessons")
        steps = lesson["steps"]
        count = calls([c for step in steps.values() for c in step.get("calls", [])])
        if key == "n":
            if ("approval" in lesson or "predictions" in record or
                    steps["compose"].get("error") != "need_answer"):
                raise ValueError("Missing answer ignored")
            print(key, "need_answer", dict(count))
            continue
        packet = read("tables", f"field_{key}.json")
        output = read("predictions", f"field_{key}.json")
        if sha(packet) != record["transfer"] or sha(output) != record["predictions"]:
            raise ValueError("Changed forecasts")
        gold = reference(key, packet["incoming"])
        if len(gold) != 12:
            raise ValueError("Missing references")
        tally = score(gold, output["rows"])
        print(key, "formation", dict(count), "transfer", dict(tally))
        total.update(tally)
    print("klm", "reviewed", dict(total))
    return total


if __name__ == "__main__":
    lesson_tallies()
    transfer("def")
    transfer("ij")
    single()
    repeated()
    fields()
