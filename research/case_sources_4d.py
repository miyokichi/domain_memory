"""Reconstruct evidence from the bytes of one synthetic workbook."""
import re
from hashlib import sha256
from phase4_io import check, digest, fields, text
from source_reader import read_sheets, _table

META = ("case_id source_id source_revision lot_id product process line purpose family "
        "format_revision mode head effective_date knowledge_as_of")
KEY = dict(lot="ロット", revision="資料版", mark="注記記号")
MEASURE = dict(KEY,role="役割",item="項目",value="値",unit="単位")
NOTES = dict(KEY,raw="原文")
CONVENTION = "対象Viaの同一測定集合について帳票で確定済みの統計量を使用し、再集計しない。"


def metadata(cells):
    rows = {}
    for addr,value in cells.items():
        match = re.fullmatch("([AB])([1-9][0-9]*)",addr)
        check(match,"metadata column")
        rows.setdefault(match[2],{})[match[1]] = value
    meta = {}
    for row in rows.values():
        k = row["A"]
        check(k not in meta,"duplicate metadata")
        meta[k] = row.get("B","")
    meta.setdefault("head","")
    fields(meta,META)
    check(all(text(meta[k]) for k in ("case_id","source_id","lot_id")),"identity")
    return meta


def table(sheets,name,schema):
    # The first row is the closed header. Rows are addressed through labels.
    cells = sheets[name]
    header = [v for k,v in cells.items() if re.fullmatch("[A-Z]+1",k)]
    check(sorted(header)==sorted(schema.values()),"unexpected columns")
    cols = {k[:-1] for k in cells if re.fullmatch("[A-Z]+1",k)}
    check(all(k.rstrip("0123456789") in cols for k in cells),"extra column")
    for row in _table(sheets,name,schema):
        values = {k:v["value"] for k,v in row.items()}
        addresses = {k:v["cell"] for k,v in row.items()}
        key = {k:values.pop(k) for k in KEY}
        yield dict(values,key=key,cells=addresses)


def interpret(raw):
    # The entire sentence must be about the same Via and the recorded statistic.
    m = re.fullmatch(r"対象Viaの(上部|底部)で測定した(平均値|最小値)。",raw or "")
    if not m:
        return ("wrong_target" if raw and not raw.startswith("対象Via") else "missing",None,None)
    return "ok", {"上部":"T","底部":"B"}[m[1]], {"平均値":"A","最小値":"M"}[m[2]]


def attach(row,notes,meta):
    key = row["key"]
    related = [n for n in notes if n["key"]["mark"]==key["mark"] and n["key"]["lot"]==key["lot"]]
    exact = [n for n in related if n["key"]==key]
    row.update(notes=exact,position=None,statistic=None,
               rejected_notes=[n for n in related if n["key"]!=key])
    if not all(map(text,key.values())):
        return "missing"
    if row["item"]!="CD" or key["lot"]!=meta["lot_id"]:
        return "wrong_target"
    if key["revision"]!=meta["source_revision"]:
        return "stale"
    if not exact:
        return "stale" if related else "missing"
    if len({n["raw"] for n in exact})!=1:
        return "conflict"
    status,row["position"],row["statistic"] = interpret(exact[0]["raw"])
    return status


def observe(data):
    check(len(data)<=8_000_000,"size")
    sheets = read_sheets(data)
    check(set(sheets)=={"案件","測定結果","注記台帳"},"worksheets")
    meta = metadata(sheets["案件"])
    checksum = sha256(data).hexdigest()
    notes = list(table(sheets,"注記台帳",NOTES))
    for n in notes:
        raw = n["raw"] or ""
        n.update(cell=n["cells"]["raw"],quote=raw,span=[0,len(raw)],sha256=checksum)
    measurements,references = [],[]
    for row in table(sheets,"測定結果",MEASURE):
        cells = row["cells"]
        row.update(sha256=checksum,sheet="測定結果",cell=cells["value"],unit_cell=cells["unit"],
                   mark_cell=cells["mark"],id=digest([checksum,cells["value"]]))
        if row["role"]=="実測":
            row["status"] = attach(row,notes,meta)
            measurements.append(row)
        else:
            check(row["role"] in ("設計値","ターゲット","規定下限表示"),"role")
            references.append(row)
    return dict(meta,source_sha256=checksum,measurements=measurements,references=references,
                convention=CONVENTION)
