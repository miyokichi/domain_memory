"""Only this isolated process decodes the opaque response table before scoring."""
from phase4_io import parse,check,text,fields


def predict(data):
    fields(data,"purpose qid table")
    p,q=data["purpose"],data["qid"]
    raw=parse(bytes.fromhex(data["table"]))
    check(raw.get("synthetic") is True,"not synthetic")
    groups=raw.get("answers",raw.get("purposes",raw))
    row=groups[p][q]
    ref="responder/answers.json#"+p+"/"+q
    if isinstance(row,dict):
        check("answer" in row and set(row)<={"answer","id","ref","evidence_id"},"response fields")
        ref=row.get("ref",row.get("evidence_id",row.get("id",ref)))
        row=row["answer"]
    check(text(ref) and text(row),"empty answer")
    return dict(purpose=p,qid=q,answer=row,ref=ref)
