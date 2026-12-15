"""Small offline reader for bundled synthetic, literal-value XLSX only."""
from pathlib import Path
import re, json, sys, zipfile, hashlib, posixpath
from xml.etree import ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]

def get_sheets(path):
    with zipfile.ZipFile(path) as z:
        if sum(x.file_size for x in z.infolist())>4_000_000:
            raise ValueError('unexpected workbook size')
        def xml(member):
            return ET.fromstring(z.read(member))
        refs={r.attrib['Id']:r.attrib['Target'] for r in xml('xl/_rels/workbook.xml.rels')
              if r.attrib.get('TargetMode')!='External'}
        strings=[''.join(t.text or '' for t in e.iterfind('.//{*}t'))
                 for e in xml('xl/sharedStrings.xml')] if 'xl/sharedStrings.xml' in z.namelist() else []
        result={}
        for s in xml('xl/workbook.xml').findall('.//{*}sheet'):
            rid=next(v for k,v in s.attrib.items() if k.endswith('}id'))
            name=posixpath.normpath(posixpath.join('xl',refs[rid])).lstrip('/')
            if not name.startswith('xl/worksheets/'):
                raise ValueError('unexpected worksheet')
            rows={}
            for cell in xml(name).findall('.//{*}c'):
                if cell.find('{*}f') is not None:
                    raise ValueError('formula outside fixture contract')
                col,num=re.fullmatch('([A-Z]+)([0-9]+)',cell.attrib['r']).groups()
                value=cell.findtext('{*}v')
                typ=cell.get('t','n')
                if typ=='inlineStr':
                    value=''.join(t.text or '' for t in cell.iterfind('.//{*}t'))
                if value is None or value=='': continue
                if typ=='s': value=strings[int(value)]
                if typ=='n': value=float(value)
                rows.setdefault(int(num),{})[col]=value
            result[s.attrib['name']]=rows
    return result

def table(sheet,fields):
    header,= [r for r in sheet.values() if set(fields)<=set(r.values())]
    indexes={f:next(k for k,v in header.items() if v==f) for f in fields}
    if any(list(header.values()).count(f)!=1 for f in fields):
        raise ValueError('duplicate column')
    for n,r in sorted(sheet.items()):
        if n<=next(i for i,v in sheet.items() if v is header) or not all(indexes[f] in r for f in fields[:2]): continue
        yield [r.get(indexes[f]) for f in fields],indexes[fields[-1]]+str(n)

def lookup(path):
    book=get_sheets(path)
    notes=list(table(book['注記台帳'],['ロット','資料版','注記記号','測定時の記録']))
    for (obs,lot,rev,mark,value),cell in table(book['測定結果'],['観測ID','ロット','資料版','注記記号','実測CD (nm)']):
        matching=[(row[3],addr) for row,addr in notes if row[:3]==[lot,rev,mark]]
        if not mark: status='missing_key'
        elif len(matching)>1: status='conflict'
        elif len(matching)==1 and matching[0][0]: status='linked'
        elif any(r[0]==lot and r[2]==mark and r[1]!=rev for r,_ in notes): status='revision_mismatch'
        else: status='not_found'
        quote,note=matching[0] if status=='linked' else (None,None)
        yield dict(id=obs,lot=lot,revision=rev,mark=mark,cell='測定結果!'+cell,value=value,
                   status=status,note=('注記台帳!'+note if note else None),quote=quote)

def baseline(quote,definition):
    hits=[s for s in definition['vocabulary'] if s in quote]
    if len(hits)!=1: return ['unknown',None,None]
    s=hits[0]
    return ['known',s,quote.index(s)]

def run():
    path=ROOT/'inputs/CD_Records.xlsx'
    definitions=json.loads((ROOT/'inputs/frozen_definitions.json').read_text(encoding='utf8'))
    rows=list(lookup(path))
    for row in rows:
        if row['status']=='linked':
            row['features']={d['temporary_id']:baseline(row['quote'],d) for d in definitions['definitions']}
    return dict(sha256=hashlib.sha256(path.read_bytes()).hexdigest(),mode='literal',rows=rows)

if __name__=='__main__':
    if len(sys.argv)!=2: raise SystemExit('python lab/read_fixture.py NEW_OUTPUT.json')
    with Path(sys.argv[1]).open('x',encoding='utf8') as f:
        json.dump(run(),f,ensure_ascii=False,indent=2)
