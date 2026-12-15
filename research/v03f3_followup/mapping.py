"""One-way projection from verified discovery payloads to run-local ASCII IDs.
No reading, networking or scoring. Preserve the original response separately.
"""
import hashlib,json,re

def unique(pairs):
    d=dict(pairs)
    if len(d)!=len(pairs):raise ValueError('duplicate JSON key')
    return d

def invalid(s): raise ValueError('nonfinite constant')

def digest(x):
    return hashlib.sha256(json.dumps(x,ensure_ascii=False,sort_keys=True,
        separators=(',',':'),allow_nan=False).encode('utf8')).hexdigest()

def project(decoded,source_sha256):
    """Call after original envelope/provenance checks. Keep other validations."""
    if not isinstance(source_sha256,str) or not re.fullmatch('[0-9a-f]{64}',source_sha256):
        raise ValueError('source digest')
    if type(decoded) is not dict or type(decoded.get('hypotheses')) is not list:
        raise ValueError('root')
    items=decoded['hypotheses']
    if not 0<=len(items)<=5:raise ValueError('count')
    seen=set();audit=[];out=[]
    for index,row in enumerate(items,1):
        if type(row) is not dict or set(row)!={'id','rule','falsifier'}:
            raise ValueError('unexpected hypothesis shape')
        name=row['id']
        if type(name) is not str or not re.fullmatch('[A-Za-z0-9_]+',name) or not name.strip('_'):
            raise ValueError('unsupported source label')
        if name in seen:raise ValueError('duplicate source label')
        seen.add(name)
        body={k:row[k] for k in ('rule','falsifier')}
        if any(type(v) is not str or not v.strip() for v in body.values()):
            raise ValueError('missing text')
        alias=f'H{index:02d}'
        audit.append(dict(local_id=alias,model_label=name,position=index,
           semantic_payload_sha256=digest(body),source_row_sha256=digest(row),
           binding_sha256=digest([source_sha256,index,row])))
        out.append(dict(id=alias,**body))
    manifest=dict(source_sha256=source_sha256,bindings=audit,projection_sha256=digest(out))
    return out,manifest

def verify(original,sha,projected,manifest):
    p,m=project(original,sha)
    if digest(m)!=digest(manifest) or digest(p)!=digest(projected):
        raise ValueError('binding altered')
