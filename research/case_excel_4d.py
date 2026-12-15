"""Synthetic OOXML writer. Never staged with an observation worker."""
import base64
from io import BytesIO
from xml.sax.saxutils import escape
from zipfile import ZipFile, ZipInfo
from phase4_io import fields, check

MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG = "http://schemas.openxmlformats.org/package/2006"
MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml."
MEASURE = "ロット 資料版 役割 項目 値 単位 注記記号".split()
NOTES = "ロット 資料版 注記記号 原文".split()


def sheet(rows):
    body = []
    for n,row in enumerate(rows,1):
        cells = []
        for i,value in enumerate(row):
            check(type(value) is str, "cell type")
            ref = chr(65+i)+str(n)
            cells.append(f'<c r="{ref}" t="inlineStr"><is><t xml:space="preserve">{escape(value)}</t></is></c>')
        body.append(f'<row r="{n}">{"".join(cells)}</row>')
    return f'<worksheet xmlns="{MAIN}"><sheetData>{"".join(body)}</sheetData></worksheet>'


def workbook(spec):
    fields(spec,"meta rows notes reverse")
    check(type(spec["reverse"]) is bool,"layout")
    tables = {"案件": sorted(spec["meta"].items())}
    for name,header,key in (("測定結果",MEASURE,"rows"),("注記台帳",NOTES,"notes")):
        rows = spec[key]
        check(all(len(row)==len(header) for row in rows),"row width")
        tables[name] = ([header[::-1]]+[row[::-1] for row in reversed(rows)]
                        if spec["reverse"] else [header,*rows])
    buf = BytesIO()
    with ZipFile(buf,"w") as z:
        def put(path,xml):
            z.writestr(ZipInfo(path,(2000,1,1,0,0,0)),xml.encode("utf8"))
        def links(entries):
            return f'<Relationships xmlns="{PKG}/relationships">{entries}</Relationships>'
        put("_rels/.rels",links(f'<Relationship Id="rId1" Type="{REL}/officeDocument" Target="xl/workbook.xml"/>'))
        types = [f'<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>',
                 '<Default Extension="xml" ContentType="application/xml"/>',
                 f'<Override PartName="/xl/workbook.xml" ContentType="{MIME}sheet.main+xml"/>']
        sheets,rels = [],[]
        for i,(name,rows) in enumerate(tables.items(),1):
            target = f"worksheets/sheet{i}.xml"
            put("xl/"+target,sheet(rows))
            sheets.append(f'<sheet name="{name}" sheetId="{i}" r:id="rId{i}"/>')
            rels.append(f'<Relationship Id="rId{i}" Type="{REL}/worksheet" Target="{target}"/>')
            types.append(f'<Override PartName="/xl/{target}" ContentType="{MIME}worksheet+xml"/>')
        put("xl/_rels/workbook.xml.rels",links("".join(rels)))
        put("xl/workbook.xml",f'<workbook xmlns="{MAIN}" xmlns:r="{REL}"><sheets>{"".join(sheets)}</sheets></workbook>')
        put("[Content_Types].xml",f'<Types xmlns="{PKG}/content-types">{"".join(types)}</Types>')
    return buf.getvalue()


def predict(spec):
    return base64.b64encode(workbook(spec)).decode("ascii")
