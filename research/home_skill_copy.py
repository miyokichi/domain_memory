"""Only staged in a new, disposable lab workspace by the offline comparison."""
from decimal import Decimal
import re
from phase4_io import digest,parse,check

KEYS=("excel","evidence","format","repeat","unit","revision")


def predict(job):
    config=job["config"]
    check(set(config)==set(KEYS) and all(type(x) is bool for x in config.values()),"invalid switches")
    data=job["example"]
    out=dict(input_sha256=digest(data),answer=None,quote=None,calls=1,questions=0,error=None)
    if config["revision"] and data["revision"]!=data["requested"]:
        return dict(out,error="revision_mismatch")
    rows=data["rows"]
    if config["excel"]:
        candidates=[r for r in rows if r["mark"]==data["mark"]]
        if len(candidates)!=1:
            return dict(out,error="ambiguous")
        row=candidates[0]
    else:
        row=rows[0]
    if not row["note"]:
        return dict(out,questions=int(config["evidence"]),calls=1 if config["repeat"] else 2,error="missing")
    text=row["response"]
    if config["format"]:
        fence=chr(96)*3
        match=re.fullmatch(fence+r"json\n(.*?)\n"+fence,text,re.S)
        if match:
            text=match[1]
    try:
        obj=parse(text)
        check(isinstance(obj,dict) and set(obj)=={"quote"} and obj["quote"]==row["note"],"quote")
    except ValueError:
        return dict(out,error="invalid_output")
    if config["unit"] and row["unit"] not in ("nm","µm"):
        return dict(out,error="unit")
    value=Decimal(row["value"])*(1000 if row["unit"]=="µm" else 1)
    return dict(out,answer="OK" if value>=200 else "NG",quote=obj["quote"])
