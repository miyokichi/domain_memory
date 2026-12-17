"""Run a model's SELECT on one typed case in a fresh SQLite database.

Never install extensions, read from the evidence store, or execute Python from the model.
"""
from contextlib import closing
from datetime import date
import re
import sqlite3
from time import monotonic

from .common import Problem, encode, identifier, many, number, obj, require, text
from .concepts import check_concepts


FUNCTIONS = frozenset("""
    abs avg ceil ceiling coalesce count floor ifnull iif instr length lower ltrim
    max min mod nullif replace round rtrim sign substr substring sum total trim typeof upper
    row_number rank dense_rank lag lead
""".split())
TYPES = ("integer", "number", "text", "boolean", "date")
RESERVED = ("items", "rowid", "oid")


def _typed(value, kind):
    if kind == "integer":
        return type(value) is int and number(value)
    if kind == "number":
        return number(value)
    if kind == "boolean":
        return type(value) is bool
    if kind == "date":
        try:
            return type(value) is str and date.fromisoformat(value).isoformat() == value
        except ValueError:
            return False
    return type(value) is str and 0 < len(value) <= 1024 and bool(value.strip()) and "\0" not in value


def fields(specs, label):
    names = set()
    for spec in many(specs, label, 0, 32):
        obj(spec, ("name", "type", "meaning"), ("unit", "choices", "min", "max", "optional"), label)
        name = identifier(spec["name"], label)
        require(name not in names and name not in RESERVED, "duplicate_or_reserved_field", name)
        names.add(name)
        text(spec["meaning"], name)
        kind = spec["type"]
        require(kind in TYPES, "unknown_field_type", name)
        if "unit" in spec:
            text(spec["unit"], name, 32)
        require(type(spec.get("optional", False)) is bool, "invalid_optional", name)
        if "choices" in spec:
            options = many(spec["choices"], name, 1, 80)
            require(all(_typed(v, kind) for v in options) and len(set(options)) == len(options),
                    "invalid_choices", name)
        for key in ("min", "max"):
            if key in spec:
                require(kind in ("integer", "number") and _typed(spec[key], kind), "invalid_bound", name)
        if "min" in spec and "max" in spec:
            require(spec["min"] <= spec["max"], "reversed_bounds", name)
    return names


def check_shape(model):
    """The task's concepts and attributes come from the learner, not this program."""
    obj(model, ("purpose", "scope", "inputs", "rules", "sql"),
        ("items", "concepts", "min_items", "result_type"), "model")
    if "result_type" in model:
        require(model["result_type"] in ("integer", "number", "text"), "wrong_result_type")
    for key in ("purpose", "scope"):
        text(model[key], key, 1200)
    inputs = fields(model["inputs"], "inputs")
    items = fields(model.get("items", []), "items")
    if "min_items" in model:
        require(items and type(model["min_items"]) is int and 0 <= model["min_items"] <= 200,
                "invalid_min_items")
    require(inputs or items, "no_inputs")
    check_concepts(model)
    seen = set()
    for rule in many(model["rules"], "rules"):
        obj(rule, ("id", "claim", "citations"), field="rule")
        ref = identifier(rule["id"], "rule.id")
        require(ref not in seen, "duplicate_rule", ref)
        seen.add(ref)
        text(rule["claim"], ref, 1200)
        many(rule["citations"], ref + ".citations", 1, 8)
    sql = text(model["sql"], "sql", 12000)
    require(re.match(r"(?i)^\s*(select|with)\b", sql), "select_required")
    # SQLite otherwise interprets a misspelled double-quoted column as a string.
    require('"' not in sql, "use_single_quotes_for_literals", "SQL identifiers: [name]")


def _check_record(specs, row, prefix=""):
    if not isinstance(row, dict):
        return "invalid_record", prefix
    extra = row.keys() - {s["name"] for s in specs}
    if extra:
        return "unknown_input", prefix + sorted(extra)[0]
    for spec in specs:
        name = spec["name"]
        value = row.get(name)
        if value is None or (isinstance(value, str) and not value.strip()):
            if spec.get("optional"):
                continue
            return "missing_input", prefix + name
        if not _typed(value, spec["type"]):
            return "invalid_" + spec["type"], prefix + name
        if (("min" in spec and value < spec["min"]) or ("max" in spec and value > spec["max"])
                or ("choices" in spec and value not in spec["choices"])):
            return "out_of_scope", prefix + name
    return None


def input_problem(model, case):
    if not isinstance(case, dict):
        return "invalid_record", "job"
    job = dict(case)
    if model.get("items"):
        rows = job.pop("items", None)
        if rows is None:
            return "missing_input", "items"
        if not isinstance(rows, list) or len(rows) > 200:
            return "invalid_items", "items"
        if len(rows) < model.get("min_items", 0):
            return "insufficient_items", "items"
        for i, row in enumerate(rows):
            failure = _check_record(model["items"], row, f"items[{i}].")
            if failure:
                return failure
    return _check_record(model["inputs"], job)


def _table(db, name, specs, rows):
    if not specs:
        return
    columns = [s["name"] for s in specs]
    db.execute(f"CREATE TABLE {name} (" + ",".join(f"[{c}]" for c in columns) + ")")
    sql = f"INSERT INTO {name} VALUES (" + ",".join("?" for _ in columns) + ")"
    db.executemany(sql, [[None if isinstance(r.get(c), str) and not r[c].strip() else r.get(c)
                         for c in columns] for r in rows])


def _restrict(db, reads):
    def guard(op, target, detail, namespace, origin):
        if op == sqlite3.SQLITE_SELECT:
            return sqlite3.SQLITE_OK
        if op == sqlite3.SQLITE_READ and target in ("job", "items") and namespace in ("main", None):
            if detail and detail.lower() in ("rowid", "_rowid_", "oid"):
                return sqlite3.SQLITE_DENY
            if detail or target == "items":
                reads.add((target, detail))
            return sqlite3.SQLITE_OK
        # An outer FROM over a CTE whose columns are referenced only from scalar
        # subqueries produces a zero-column read with no database. It is not an
        # additional business input. Real backing tables are authorized separately.
        if (op == sqlite3.SQLITE_READ and namespace is None and detail == "" and target
                and not target.lower().startswith(("sqlite_", "pragma_"))):
            return sqlite3.SQLITE_OK
        if op == sqlite3.SQLITE_FUNCTION and detail.lower() in FUNCTIONS:
            return sqlite3.SQLITE_OK
        return sqlite3.SQLITE_DENY

    require(hasattr(db, "setlimit"), "requires_python_3_11")
    for key, value in (
        (sqlite3.SQLITE_LIMIT_LENGTH, 65536), (sqlite3.SQLITE_LIMIT_SQL_LENGTH, 48000),
        (sqlite3.SQLITE_LIMIT_COLUMN, 64), (sqlite3.SQLITE_LIMIT_EXPR_DEPTH, 50),
        (sqlite3.SQLITE_LIMIT_COMPOUND_SELECT, 10), (sqlite3.SQLITE_LIMIT_VDBE_OP, 12000),
        (sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, 0), (sqlite3.SQLITE_LIMIT_ATTACHED, 0),
        (sqlite3.SQLITE_LIMIT_FUNCTION_ARG, 16),
    ):
        db.setlimit(key, value)
    db.execute("PRAGMA query_only=ON")
    db.set_authorizer(guard)
    remaining = 500
    until = monotonic() + 1

    def limit():
        nonlocal remaining
        remaining -= 1
        return remaining < 0 or monotonic() > until

    db.set_progress_handler(limit, 500)


def _select(model, case, reverse):
    reads = set()
    try:
        with closing(sqlite3.connect(":memory:", cached_statements=0)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA temp_store=MEMORY")
            if reverse:
                db.execute("PRAGMA reverse_unordered_selects=ON")
            _table(db, "job", model["inputs"], [case])
            _table(db, "items", model.get("items", []), case.get("items", []))
            _restrict(db, reads)
            cursor = db.execute(model["sql"])
            require(reads, "no_business_input_read")
            names = [x[0] for x in cursor.description or []]
            require(len(names) == len(set(names)) and {"result", "basis"} <= set(names)
                    and all(re.fullmatch("[a-z][a-z0-9_]{0,47}", x) for x in names),
                    "expected_result_and_basis", "Use AS result, AS basis, optional AS reason, named values")
            rows = cursor.fetchmany(2)
            require(len(rows) == 1, "expected_one_row", "Return one row even when undecidable")
            out = dict(zip(names, rows[0]))
    except (sqlite3.Error, OverflowError, MemoryError) as exc:
        raise Problem("query_rejected", str(exc)[:250]) from exc
    require(all(v is None or number(v) or _typed(v, "text") for v in out.values()),
            "unsupported_output")
    basis = text(out["basis"], "basis", 256)
    ids = [i.strip() for i in basis.split(",")]
    require(set(ids) <= {r["id"] for r in model["rules"]} and len(ids) == len(set(ids)),
            "unknown_rule", basis)
    out["basis"] = ",".join(ids)
    if out["result"] is None:
        text(out.get("reason"), "reason for hold")
    else:
        if "result_type" in model:
            require(_typed(out["result"], model["result_type"]), "wrong_result_type", model["result_type"])
        require(out.get("reason") is None, "reason_only_for_hold")
        out.pop("reason", None)
    return out


def calculate(model, case):
    """A missing business fact is a hold. A bad model raises Problem, never returns a judgment."""
    issue = input_problem(model, case)
    if issue:
        return {"result": None, "reason": issue[0], "field": issue[1]}
    out = _select(model, case, False)
    if model.get("items"):
        require(encode(out) == encode(_select(model, case, True)), "order_dependent_query",
                "Use an explicit ordering with a unique tie breaker")
    return out
