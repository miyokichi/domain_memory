"""Closed T1 worker. Only the standard library. No fit/search/grading imports."""
import hashlib
import itertools
import json
import os
from pathlib import Path
import re
import sys


class Invalid(ValueError):
    pass


def require(condition,code):
    if not condition:
        raise Invalid(code)


def encode(obj):
    return json.dumps(obj,sort_keys=True,ensure_ascii=False,allow_nan=False,separators=(",",":")).encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def decode(raw):
    def unique(pairs):
        d=dict(pairs)
        require(len(d)==len(pairs),"duplicate_key")
        return d
    obj=json.loads(raw.decode("utf-8"),object_pairs_hook=unique)
    encode(obj)
    return obj


def name(value):
    return isinstance(value,str) and bool(value.strip()) and value.isprintable()


def index_inputs(basis,data):
    require(type(data) is dict and set(data)-{"scope"} in ({"synthetic","items"},{"schema","synthetic","items"})
            and ("scope" not in data or isinstance(data["scope"],str))
            and data["synthetic"] is True and ("schema" not in data or name(data["schema"])),"schema")
    require(isinstance(data["items"],list) and len(data["items"])==6,"input_count")
    known=basis["known"]
    require(len(known)==len(set(known))==3 and basis["other"]==[0,1,2,3],"domain")
    domain=list(itertools.product([0,1],[0,1],[0,1],basis["other"]))
    blocked=set(basis["blocked"])
    require(all(i in blocked for i,x in enumerate(domain) if x[-1]<3),"missing_exclusions")
    result={}
    for row in data["items"]:
        require(type(row) is dict and set(row)=={"id","methods","complete"} and row["complete"] is True,
                "incomplete_or_extra_field")
        key=row["id"]
        require(name(key) and key not in result and key not in basis["excluded_ids"],"input_id")
        ms=row["methods"]
        require(type(ms) is list and ms and all(map(name,ms)) and len(set(ms))==len(ms),"methods")
        coord=tuple(int(k in ms) for k in known)+(len(set(ms)-set(known)),)
        require(coord in domain,"out_of_domain")
        i=domain.index(coord)
        require(i not in blocked,"prior_overlap")
        require(i not in result.values(),"feature_collision")
        result[key]=i
    return result


def project(basis,data):
    indexes=index_inputs(basis,data)
    snapshots=basis["snapshots"]
    require(len(snapshots)==len({s["snapshot_id"] for s in snapshots.values()})==27,"snapshot_count")
    rows=[]
    for key,s in sorted(snapshots.items()):
        vectors=s["vectors"]
        require(all(re.fullmatch("[01]{32}",v) for v in vectors.values()) and
                len(set(vectors.values()))==len(vectors),"vectors")
        for case,i in sorted(indexes.items()):
            groups={label:sorted(k for k,v in vectors.items() if v[i]==bit)
                    for label,bit in (("include","1"),("exclude","0"))}
            if not vectors:
                result,reason="hold","no_candidate"
            elif groups["include"] and groups["exclude"]:
                result,reason="hold","disagreement"
            else:
                result="include" if groups["include"] else "exclude"
                reason="unanimous_hypothesis"
            rows.append(dict(series=key,snapshot_id=s["snapshot_id"],input_id=case,state_index=i,
                             status="ok",prediction=result,basis=reason,groups=groups,
                             hold_reason=reason if result=="hold" else None))
    require(len(rows)==162,"row_count")
    return rows


def worker():
    here=Path.cwd()
    source=Path(sys.argv[1])
    files={here/"basis.json":"basis",source:"input"}
    output=here/"predictions.json"
    require({p.name for p in here.iterdir()}=={"basis.json","transfer_projection_v2.py"},"staging")
    require(source.is_absolute() and source.resolve()==source and source.stat().st_nlink==1,"input_path")
    reads=[]
    def audit(event,args):
        if event.startswith(("socket.","subprocess.","os.system","sqlite3.","ctypes.","os.listdir","os.scandir")):
            raise Invalid("forbidden_operation")
        if event=="open":
            p=Path(args[0])
            if p==output and args[1]=="x":return
            require(p in files and args[1]=="r","unlisted_file")
            reads.append(files[p])
    sys.addaudithook(audit)
    raw=(here/"basis.json").read_bytes()
    require(sha(raw)==sys.argv[2],"basis_hash")
    basis=decode(raw)
    data=source.read_bytes()
    require(sha(data)==sys.argv[3],"input_hash")
    rows=project(basis,decode(data))
    require(reads==["basis","input"],"read_audit")
    common=dict(synthetic=True,shadow=True,can_decide=False,can_publish=False,fit=basis["fit"],
                basis_sha256=sha(raw),input_sha256=sha(data))
    result=encode(dict(common,rows=rows))+b"\n"
    with output.open("xb") as f:f.write(result)
    return dict(common,reads=reads,rows=len(rows),inputs=6,snapshots=27,overlaps=0,
                output_sha256=sha(result),status="ok")


if __name__=="__main__":
    try:
        receipt=worker()
    except Invalid as exc:
        receipt=dict(status="error",code=str(exc))
    except Exception:
        receipt=dict(status="error",code="invalid_input_or_processing_failure")
    sys.stdout.buffer.write(encode(receipt))
