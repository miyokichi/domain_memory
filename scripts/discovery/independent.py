"""Local operator examples, separate from the public MCP event stream.

A check is bound to one already fixed candidate. Still applicable examples,
including earlier failures, are rerun before a revision can be adopted.
"""
from datetime import datetime, timezone
from itertools import product

from .common import Problem, decode, digest, encode, number, require, text
from .engine import calculate, input_problem


def finite_cases(model):
    """Enumerate a small closed set without looking at any expected result."""
    if model.get("items") or not model["inputs"]:
        return []
    choices, size = {}, 1
    for field in model["inputs"]:
        if field.get("optional") or field["type"] == "number":
            return []
        if field.get("choices"):
            values = field["choices"]
        elif field["type"] == "boolean":
            values = (False, True)
        elif field["type"] == "integer" and "min" in field and "max" in field:
            if field["max"] - field["min"] >= 32:
                return []
            values = range(field["min"], field["max"] + 1)
        else:
            return []
        size *= len(values)
        if size > 32:
            return []
        choices[field["name"]] = values
    cases = [dict(zip(choices, row, strict=True)) for row in product(*choices.values())]
    return [case for case in cases if not input_problem(model, case)]


def covered_table(model, tests):
    """Return every declared valid input only if the public tests already cover all of them."""
    valid = finite_cases(model)
    known = {digest(t["input"]) for t in tests}
    return valid if all(digest(c) in known for c in valid) else []


def signature(case):
    """Conservative match for examples with no case ID. Never reorder rows for SQL."""
    if not isinstance(case, dict):
        return digest(case)
    def canonical(value):
        if isinstance(value, dict):
            return {k: canonical(v) for k, v in value.items() if v is not None and v != ""}
        if isinstance(value, list):
            return [canonical(v) for v in value]
        if isinstance(value, float) and value.is_integer():
            return int(value)
        return value
    normalized = canonical(case)
    if isinstance(normalized.get("items"), list):
        normalized["items"] = sorted(normalized["items"], key=encode)
    return digest(normalized)


class OperatorChecks:
    """Private append-only records. Use the same SQLite transaction as adoption."""

    def __init__(self, stream):
        self.db = stream.db
        self.db.execute("CREATE TABLE IF NOT EXISTS operator_checks "
                        "(seq INTEGER PRIMARY KEY, body TEXT NOT NULL, checksum TEXT NOT NULL)")
        self.tail, self.active, self.count = "", {}, 0
        for seq, body, checksum in self.db.execute(
                "SELECT seq,body,checksum FROM operator_checks ORDER BY seq"):
            record = decode(body)
            require(seq == self.count + 1 and record.get("prev") == self.tail
                    and digest(record) == checksum, "history_changed", f"v{seq}")
            if "retire" in record:
                require(record["retire"] in self.active, "history_changed")
                del self.active[record["retire"]]
            else:
                if "rechecks" in record:
                    previous = self.active.pop(record["rechecks"], None)
                    require(previous and digest(previous["input"]) == digest(record["input"])
                            and previous["expected"] == record["expected"], "history_changed")
                self.active[f"v{seq}"] = record
            self.tail, self.count = checksum, seq
        # Detect an accidentally truncated private log, including after a backup restore.
        last = stream.last("adoption")
        if last:
            seal = stream.get(last).get("operator_seal")
            if seal:
                row = self.db.execute("SELECT checksum FROM operator_checks WHERE seq=?", (seal["seq"],)).fetchone()
                require(row and row[0] == seal["checksum"], "history_changed", "operator_checks")

    def _append(self, data):
        record = dict(data, recorded=datetime.now(timezone.utc).isoformat(), prev=self.tail)
        self.count += 1
        self.tail = digest(record)
        self.db.execute("INSERT INTO operator_checks VALUES (?,?,?)", (self.count, encode(record), self.tail))
        return f"v{self.count}"

    def retire(self, key, reason):
        require(key in self.active, "unknown_example", key)
        return self._append({"retire": key, "reason": text(reason, "reason", 1000)})

    @staticmethod
    def compare(model, inputs, expected):
        try:
            output = calculate(model, inputs)
        except Problem as exc:
            return {"matched": False, "actual": exc.report()}
        return {"matched": output["result"] == expected, "actual": output}

    def record(self, candidate, inputs, expected):
        require(isinstance(inputs, dict) and len(encode(inputs)) <= 64000, "invalid_case")
        require(expected is None or number(expected) or
                (type(expected) is str and expected.strip() and len(expected) <= 1024), "invalid_expected_value")
        fingerprint = signature(inputs)
        closed = candidate["independent"].get("closed")
        require(closed or not any(signature(t["input"]) == fingerprint for t in candidate["report"]["tests"]),
                "already_a_test")
        link = {}
        for key, item in self.active.items():
            if signature(item["input"]) != fingerprint:
                continue
            # Reaffirming an unchanged answer cannot erase an earlier mismatch.
            require(closed and item["version"] != candidate["version"] and
                    digest(item["input"]) == digest(inputs) and item["expected"] == expected,
                    "already_checked")
            link["rechecks"] = key
        require(link or len(self.active) < 128, "too_many_operator_checks")
        result = self.compare(candidate["arguments"]["model"], inputs, expected)
        key = self._append({"version": candidate["version"], "input": inputs,
                            "expected": expected, **link, **result})
        return {"id": key, **result}

    def report(self, version, model, tests):
        results = []
        for key, item in self.active.items():
            check = self.compare(model, item["input"], item["expected"])
            results.append({"id": key, "version": item["version"], "input": item["input"],
                            "expected": item["expected"], **check})
        fresh = sum(r["version"] == version and r["matched"] and r["expected"] is not None
                    for r in results)
        failed = [r["id"] for r in results if not r["matched"]]
        report = {"results": results, "fresh": fresh, "failed": failed, "ready": fresh > 0 and not failed}
        possible = covered_table(model, tests)
        if possible:
            verified = {digest(r["input"]) for r in results if r["matched"] and r["version"] == version}
            remaining = [case for case in possible if digest(case) not in verified]
            report["closed"] = {"total": len(possible), "remaining": remaining}
            report["ready"] = report["ready"] and not remaining
        return report
