"""JSON-based CLI and small stdio MCP server for Little Agent."""
import argparse
import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from .learn import contrast, learn_header
from .memory import Memory, SCOPE, dump, resolve

STR = {"type": "string", "minLength": 1}
def obj(props, required=None):
    return {"type": "object", "properties": props, "additionalProperties": False,
            "required": list(props) if required is None else required}


def strings(names):
    return {k: STR for k in names.split()}


def array(item):
    return {"type": "array", "items": item}


scope = strings(SCOPE + " report layout date")
cell = obj(strings("source revision location header value unit"))
query = obj(dict(scope, cells=array(cell)))
pair = strings("design measured")
TOOLS = [
    ("context", "案件の製品・工程・項目・ライン・帳票・書式版・基準日から規定と欄の意味を取得。日付はYYYY-MM-DD。", obj(scope)),
    ("check", "実測下限を判定し履歴に記録。値は十進文字列。根拠とUNKNOWNの理由も返す。", query),
    ("diagnose", "履歴を記録せず候補、採否理由、根拠、次に調べる情報を返す。資料で解決できない場合のみ質問。", query),
    ("contrast", "既定の4仮説を例で絞り、次に確認する仮想例を返す。全てnm。規定の承認には使えない。",
     obj(dict(samples=array(obj(dict(pair, result={"enum":["OK","NG"]}))), probes=array(obj(pair))))),
    ("suggest_header", "訂正と照合して実測欄の候補を保存。資料の指定にはsourceとrevisionを併用。確認と公開は担当者が行う。",
     obj(dict(finding_id=STR, corrected=query, location=STR, source=STR, revision=STR),
         required=["finding_id"])),
]


def tool(mem, name, args):
    if name == "check":
        return mem.check(args)
    if name == "diagnose":
        return mem.diagnose(args)
    if name == "context":
        v, model = mem.version()
        return dict(resolve(model, args), version=v)
    if name == "contrast":
        return contrast(args["samples"], args["probes"])
    if name == "suggest_header":
        return mem.propose(learn_header(mem, **args))
    raise ValueError("unknown tool")


def rpc(mem, req):
    if "id" not in req:
        return None
    base = {"jsonrpc":"2.0", "id":req["id"]}
    method, p = req.get("method"), req.get("params", {})
    if method == "initialize":
        requested = p.get("protocolVersion")
        protocol = requested if requested in ("2025-06-18","2025-03-26","2024-11-05") else "2025-06-18"
        result = dict(protocolVersion=protocol, capabilities={"tools":{}},
                      serverInfo={"name":"domain-memory","version":"0.2.0-dev"})
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools":[dict(name=n, description=d, inputSchema=s) for n,d,s in TOOLS]}
    elif method == "tools/call":
        try:
            text = dump(tool(mem,p["name"],p.get("arguments", {})))
            failed = False
        except (ValueError, KeyError, TypeError, AttributeError, sqlite3.Error) as e:
            text, failed = str(e), True
        result = dict(content=[dict(type="text",text=text)], isError=failed)
    else:
        return dict(base,error={"code":-32601,"message":"unknown method"})
    return dict(base,result=result)


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def main():
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    cli = argparse.ArgumentParser(description="One database per trusted workspace")
    cli.add_argument("--db", required=True)
    sub = cli.add_subparsers(dest="action", required=True)
    for action, args in {
        "serve":"", "context":"file", "check":"file", "diagnose":"file", "contrast":"file",
        "suggest":"finding_id", "import-review":"file", "import-db":"file review_id",
        "review-binding":"draft", "confirm-binding":"draft reviewer",
        "propose":"file", "evaluate":"draft suite", "approve":"draft suite reviewer",
        "impact":"", "version":"", "pending":"", "reject":"draft reason", "finding":"finding_id",
    }.items():
        p = sub.add_parser(action)
        if action == "approve":
            p.add_argument("--accept-diff", help="SHA-256 from evaluate for a resolved mapping")
        if action == "confirm-binding":
            p.add_argument("--accept-candidate", required=True, help="SHA-256 from review-binding")
        if action == "diagnose":
            p.add_argument("--version", type=int, help="replay with an earlier published version")
        for key in args.split():
            p.add_argument(key, type=int if key=="draft" else str)
        if action == "suggest":
            p.add_argument("file", nargs="?")
            p.add_argument("location", nargs="?")
            p.add_argument("--source")
            p.add_argument("--revision")
    a = cli.parse_args()
    if a.action == "import-db" and Path(a.db).exists() and Path(a.db).samefile(a.file):
        cli.error("work-review source and Domain Memory database must be different files")
    with closing(Memory(a.db, readonly=a.action == "diagnose")) as m:
        if a.action == "serve":
            for line in sys.stdin:
                req = {}
                try:
                    req = json.loads(line)
                    response = rpc(m, req)
                except (ValueError, KeyError, TypeError, AttributeError) as e:
                    response = {"jsonrpc":"2.0","id":req.get("id") if isinstance(req,dict) else None,
                                "error":{"code":-32600,"message":str(e)}}
                if response is not None:
                    print(dump(response),flush=True)
            return
        if a.action in ("check", "context", "contrast"):
            result = tool(m, a.action, read(a.file))
        elif a.action == "diagnose":
            result = m.diagnose(read(a.file), version=a.version)
        elif a.action == "import-db":
            result = m.import_db(a.file, a.review_id)
        elif a.action == "import-review":
            result = m.import_review(read(a.file))
        elif a.action == "propose":
            result = m.propose(read(a.file))
        elif a.action == "suggest":
            result = m.propose(learn_header(m, a.finding_id, read(a.file) if a.file else None, a.location,
                                            source=a.source, revision=a.revision))
        elif a.action == "review-binding":
            result = m.review_binding(a.draft)
        elif a.action == "confirm-binding":
            result = m.confirm_binding(a.draft, a.reviewer, a.accept_candidate)
        elif a.action == "evaluate":
            result = m.evaluate(a.draft,read(a.suite))
        elif a.action == "approve":
            result = m.approve(a.draft, read(a.suite), a.reviewer, accept_diff=a.accept_diff)
        elif a.action == "reject":
            result = m.reject(a.draft,a.reason)
        elif a.action == "finding":
            result = m.finding(a.finding_id)
        elif a.action == "version":
            result = m.version()
        elif a.action == "pending":
            result = [dict(r) for r in m.db.execute(
                "SELECT id,parent,edit,created FROM drafts WHERE state='pending'")]
        elif a.action == "impact":
            result = list(m.impact())
        print(json.dumps(result, indent=2, ensure_ascii=False))


def cli():
    try:
        main()
    except (OSError, sqlite3.Error, ValueError, KeyError, AttributeError, TypeError) as e:
        sys.exit(f"Error: {e}")


if __name__ == "__main__":
    cli()
