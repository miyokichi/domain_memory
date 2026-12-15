"""S0 only. Independent OOXML reading and logical-to-physical bijection."""
import hashlib
import io
import json
import re
import zipfile
from decimal import Decimal
from xml.etree import ElementTree


def require(ok,reason):
    if not ok:
        raise ValueError(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(obj):
    return json.dumps(obj,sort_keys=True,ensure_ascii=False,allow_nan=False,separators=(",",":")).encode()


def amount(s,signed=False):
    pattern = ("-?" if signed else "")+r"\d{1,65}(?:\.\d{1,64})?"
    require(type(s) is str and re.fullmatch(pattern,s,re.ASCII),"decimal field")
    return Decimal(s)


def convert(value,unit):
    require(unit in ("nm","µm"),"invalid unit")
    d = amount(value)
    sign,digits,power = d.as_tuple()
    return Decimal((sign,digits,power+(3 if unit=="µm" else 0)))


class BrokenWorkbook(Exception):
    """Physical failure, distinguished from a mapping or integrity violation."""


def tables(data):
    def parse(part):
        body = package.read(part)
        require(b"<!DOCTYPE" not in body.upper() and b"\0" not in body,"unsupported XML")
        return ElementTree.fromstring(body)

    def string(node):
        return "".join(t.text or "" for t in node.iterfind(".//{*}t"))

    with zipfile.ZipFile(io.BytesIO(data)) as package:
        members = package.infolist()
        require(len(members)==len(set(package.namelist()))<=256 and
                sum(x.file_size for x in members)<=8000000,"package size")
        paths = {}
        for rel in parse("xl/_rels/workbook.xml.rels"):
            rid = rel.attrib["Id"]
            require(rid not in paths and rel.get("TargetMode","Internal")=="Internal","relationship")
            paths[rid]=rel.attrib["Target"]
        strings = ([string(si) for si in parse("xl/sharedStrings.xml")]
                   if "xl/sharedStrings.xml" in package.namelist() else [])
        result = {}
        for sheet in parse("xl/workbook.xml").iterfind(".//{*}sheet"):
            name = sheet.attrib["name"]
            require(name not in result,"sheet duplication")
            rel, = [v for k,v in sheet.items() if k.endswith("}id")]
            path = paths[rel]
            path = path[1:] if path.startswith("/") else "xl/"+path
            require(re.fullmatch(r"xl/worksheets/[\w.-]+\.xml",path),"worksheet")
            rows = {}
            for cell in parse(path).iterfind(".//{*}row/{*}c"):
                address = cell.attrib["r"]
                match = re.fullmatch(r"([A-Z]+)([1-9][0-9]*)",address)
                require(match and cell.find("{*}f") is None,"invalid cell")
                column,n = match.groups()
                fields = rows.setdefault(int(n),{})
                kind = cell.get("t","n")
                require(column not in fields and kind in ("s","inlineStr","str","n"),"cell type")
                value = cell.findtext("{*}v","")
                if kind=="inlineStr":
                    value=string(cell)
                elif kind=="s":
                    require(value.isdigit(),"string index")
                    value=strings[int(value)]
                fields[column]=(value,name+"!"+address)
            result[name]=rows
        require(set(result)=={"案件","測定結果","注記台帳"},"sheet set")
        return result


def records(rows,columns):
    header = {column:entry[0] for column,entry in rows[1].items()}
    require(sorted(header.values())==sorted(columns),"unexpected header")
    for number,values in rows.items():
        if number==1 or not any(v for v,_ in values.values()):
            continue
        require(values.keys()<=header.keys(),"extra cell")
        yield {name:values.get(column,("",None)) for column,name in header.items()}


def inspect_xlsx(data,desc,ledger,theme):
    try:
        sheets=tables(data)
        meta={}
        for pair in sheets["案件"].values():
            require(set(pair)=={"A","B"} and pair["A"][0] not in meta,"metadata")
            meta[pair["A"][0]]=pair["B"][0]
        rows=list(records(sheets["測定結果"],"項目 値 ロット 単位 注記記号 資料版 役割".split()))
        notes=list(records(sheets["注記台帳"],"原文 注記記号 ロット 資料版".split()))
    except (KeyError,IndexError,ValueError,ElementTree.ParseError,zipfile.BadZipFile,RuntimeError,
            NotImplementedError,EOFError,OverflowError) as exc:
        raise BrokenWorkbook("cannot read synthetic workbook") from exc
    require(meta==desc["meta"],"case metadata substitution")
    signature = ("mark","unit","value","lot","revision")
    physical = {}
    for row in rows:
        if row["役割"][0]!="実測":
            continue
        require(row["項目"][0]==theme["item"],"measurement item")
        key=tuple(row[c][0] for c in ("注記記号","単位","値","ロット","資料版"))
        require(key not in physical,"ambiguous physical mapping")
        physical[key]=row
    logical=[]
    for description in desc["measurements"]:
        require(set(description)==set(signature) and all(type(x) is str for x in description.values()),
                "logical measurement")
        key=tuple(description[k] for k in signature)
        require(key in physical,"logical candidate missing or duplicated")
        row=physical.pop(key)
        mark,unit,value,lot,revision=key
        related=[n for n in notes if n["ロット"][0]==lot and n["注記記号"][0]==mark]
        quotes={n["原文"][1]:n["原文"][0] for n in related if n["資料版"][0]==revision}
        raw=set(quotes.values())
        status="ok"
        position=stat=None
        if not mark or lot!=meta["lot_id"]:
            status="missing"
        elif revision!=meta["source_revision"] or (related and not quotes):
            status="stale"
        elif len(raw)>1:
            status="conflict"
        elif not raw:
            status="missing"
        else:
            text=next(iter(raw))
            parts=re.fullmatch("対象"+re.escape(theme["subject"])+"の(上部|底部)で測定した(平均値|最小値)。",text)
            if parts:
                position="B" if parts[1]=="底部" else "T"
                stat="M" if parts[2]=="最小値" else "A"
            else:
                status="missing"
        cell=row["値"][1]
        logical.append(dict(**description,cell=cell,unit_cell=row["単位"][1],mark_cell=row["注記記号"][1],
                            quotes=quotes,status=status,position=position,statistic=stat,
                            observation=sha(encode([sha(data),cell]))))
    require(not physical and ledger==[x["cell"] for x in logical],"mapping ledger mismatch")
    return dict(meta=meta,sha256=sha(data),logical=logical)
