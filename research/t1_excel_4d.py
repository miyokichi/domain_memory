"""Single synthetic document generator. No access to fit, worker or scoring."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
from zipfile import ZipFile

from case_excel_4d import MEASURE, NOTES, sheet, workbook
from phase4_io import check, fields

ORDER = ("case_id source_id source_revision lot_id product process line purpose "
         "family format_revision mode head effective_date").split()


def render(meta, measurements, notes):
    template = workbook(dict(meta={},rows=[],notes=[],reverse=False))
    destination = BytesIO()
    with ZipFile(BytesIO(template)) as src, ZipFile(destination,"w") as dst:
        replacements = {f"xl/worksheets/sheet{i}.xml":sheet(table).encode("utf8")
                        for i,table in enumerate([meta,measurements,notes],1)}
        for item in src.infolist():
            content = replacements.get(item.filename, src.read(item))
            dst.writestr(item,content)
    return b64encode(destination.getvalue()).decode("ascii")


def predict(spec):
    fields(spec,"case_id scope tokens fixed")
    cid = spec["case_id"]
    purpose,family,mode,head = spec["scope"]
    lot = "LOT-"+cid
    meta = dict(spec["fixed"],case_id=cid,source_id="DOC-"+cid,lot_id=lot,
                purpose=purpose,family=family,mode=mode,head=head)
    check(set(meta)==set(ORDER),"metadata fields")
    rev = meta["source_revision"]
    notes,logical,actual = [],[],[]
    for i,(position,stat,value,flag) in enumerate(spec["tokens"],1):
        mark = sha256(f"{cid}|{i}".encode("ascii")).hexdigest()[:12]
        unit = "µm" if "." in value else "nm"
        logical.append(dict(mark=mark,lot=lot,revision=rev,value=value,unit=unit))
        actual.append([lot,rev,"実測","CD",value,unit,mark])
        if position=="?":
            continue
        location = {"t":"上部","b":"底部"}[position]
        for s in (["a","m"] if flag=="!" else [stat]):
            agg = {"a":"平均値","m":"最小値"}[s]
            notes.append([lot,"0" if flag=="~" else rev,mark,f"対象Viaの{location}で測定した{agg}。"])
    check(len(set(r["mark"] for r in logical))==len(logical),"mark collision")
    notes.sort(key=lambda r:(r[2],r[3]))
    def reference(role,number):
        return [lot,rev,role,"CD",number,"nm",""]
    rows = [reference("設計値","240"),*actual,reference("ターゲット","220"),reference("規定下限表示","200")]
    n = len(actual)
    if family=="B":
        rows.reverse()
        rows = [[r[j] for j in [6,5,3,0,2,1,4]] for r in [MEASURE,*rows]]
        ledger = [f"測定結果!G{4+n-i}" for i in range(1,n+1)]
    else:
        rows = [MEASURE,*rows]
        ledger = [f"測定結果!E{2+i}" for i in range(1,n+1)]
    pairs = [(k,meta[k]) for k in ORDER]
    return dict(original=render(pairs,rows,[NOTES,*notes]),
                view=render([*pairs,("knowledge_as_of","")],rows,[NOTES,*notes]),
                desc=dict(file=meta["source_id"]+".xlsx",meta=dict(meta,knowledge_as_of=""),
                          measurements=logical),ledger=ledger)
