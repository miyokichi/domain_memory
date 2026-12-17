"""Two independent calls after operator review of field definitions. Synthetic material only."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from outline import HERE, Local, OUTPUT, Problem, encode, read, write_once
from refined import samples
from stages import expression
from scripts.discovery.domain import Domain
from scripts.discovery.mcp import invoke


def selection(key):
    disclosed = read(HERE / "lessons" / (key + ".json"))
    documents = disclosed["material"]
    if key in "ej":
        plan = read(OUTPUT / (key + ".json"))["attempts"][0]
        fields = []
        for i, item in enumerate(plan["fields"], 1):
            name = item.pop("label")
            fields.append(dict(item, name="col" + str(i), meaning=name))
        table = plan["table"]
        kind = "string" if plan["result"] == "text" else "integer"
    else:
        operator = disclosed["proposal"]["model"]
        fields = operator.get("items") or operator["inputs"]
        table = "items" if "items" in operator else "job"
        kind = "integer"
    material = {"goal": documents["goal"], "manual": documents["manual"]}
    if disclosed.get("answer"):
        material["answer"] = disclosed["answer"]
    return material, fields, table, kind


def simulate(dm, material, fields, table, calculated, examples):
    refs = []
    for name, kind in (("manual", "document"), ("answer", "user")):
        if name in material:
            ref = dm.source(name, material[name], kind)
            refs.append({"source": ref["id"], "quote": material[name]})
    rule = dict(id="r", claim=" ".join(r["quote"] for r in refs), citations=refs)
    model = dict(purpose=material["goal"], scope=material["manual"], inputs=[], rules=[rule], sql=calculated)
    model["items" if table == "items" else "inputs"] = fields
    arg = dict(base="new", model=model, reason="確認した項目と資料から組み立て", tests=examples, answers=[])
    result = invoke(dm, "propose_model", arg)
    return result["checks"]


def run(local, topic):
    material, fields, table, result = selection(topic)
    print(topic, fields, flush=True)
    start = len(local.stats)
    record = dict(material=material, fields=fields, table=table, kind=result)
    try:
        record["sql"] = expression(local, material, table, fields)
        record["tests"] = samples(local, material, table, fields, result)
        with TemporaryDirectory() as tmp:
            dm = Domain(Path(tmp) / "study.sqlite3")
            report = simulate(dm, material, fields, table, record["sql"], record["tests"])
            record["checks"] = report
    except Problem as error:
        record["checks"] = {"passed": False, **error.report()}
    record["usage"] = local.stats[start:]
    write_once(OUTPUT / ("compose-" + topic + ".json"), record)
    print(topic, encode(record["checks"]), record.get("sql", ""), flush=True)


def retry(local, topic):
    data = read(OUTPUT / f"compose-{topic}.json")
    if data["checks"]["passed"] or (OUTPUT / f"retry-{topic}.json").exists():
        return
    note = {"previous_expression": data["sql"][7:].rsplit(" AS result", 1)[0],
            "report": data["checks"]}
    sql = expression(local, data["material"], data["table"], data["fields"], note)
    with TemporaryDirectory() as tmp:
        dm = Domain(Path(tmp) / "retry.sqlite3")
        report = simulate(dm, data["material"], data["fields"], data["table"], sql, data["tests"])
    write_once(OUTPUT / f"retry-{topic}.json", {"sql": sql, "checks": report, "usage": local.stats[-1]})
    print(topic, encode(report), sql, flush=True)


if __name__ == "__main__":
    local = Local("refined")
    for topic in "defij":
        if sys.argv[1:] == ["--retry"]:
            retry(local, topic)
        elif not (OUTPUT / f"compose-{topic}.json").exists():
            run(local, topic)
