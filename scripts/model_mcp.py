"""Read-only stdio MCP server for the accepted synthetic Lean model."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

if __package__:
    from .validate import MODEL, ROOT, predict, review
else:
    from validate import MODEL, ROOT, predict, review


VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
INSTRUCTIONS = (
    "合成検査票専用。describe_model で適用範囲と版を確認し、judge_vias で計算する。"
    "実測の推測や単位の補完は禁止。出典、版、条項または保留理由を報告する。"
    "未解決の食い違いがあれば案件の結論を保留する。実行エラー時は判定を作らない。"
)
MAX_ROWS = 50
MEASUREMENT = {
    "anyOf": [{"type": "number"}, {"type": "array", "items": {"type": "number"}},
              {"type": "null"}],
}
ROW = {
    "type": "object",
    "properties": {
        "via": {"type": "string", "description": "原票の行識別名"},
        "category": {"type": "string", "description": "原票の検査区分。不明なら省略"},
        "measured_diameter_nm": {**MEASUREMENT, "description": "nm と確認済みの加工後実測径。複数候補は配列"},
        "measured_diameter": {**MEASUREMENT, "description": "別記の単位または単位不明の実測径"},
        "unit": {"type": "string", "description": "明記された実測の単位。不明なら省略"},
        "design_diameter_nm": {"type": "number", "description": "設計径"},
        "diameter_nm": {"type": "number", "description": "意味が未確認の径"},
    },
    "additionalProperties": False,
}
TOOLS = [
    {"name": "describe_model", "description": "採用済み合成モデルの版・範囲・根拠・未解決事項を確認する。",
     "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False}},
    {"name": "judge_vias", "description": "合成検査票の行を入力順に Lean で判定する。設計径から実測を補わない。",
     "inputSchema": {"type": "object", "required": ["rows"], "additionalProperties": False,
                     "properties": {
                         "rows": {"type": "array", "items": ROW, "minItems": 1, "maxItems": MAX_ROWS},
                         "expected_model_sha256": {"type": "string", "description": "describe_model の model_sha256。版が違えば停止"},
                     }}},
]


def client_config():
    entry = {"command": sys.executable, "args": ["-B", "-u", str(Path(__file__).resolve())],
             "cwd": str(ROOT), "require_confirmation": True, "timeout": 190}
    elan = Path(os.environ.get("ELAN_HOME") or Path.home() / ".elan")
    if elan.is_dir():
        entry["env"] = {"ELAN_HOME": str(elan.resolve())}
    return {"mcpServers": {"domain_model": entry}}


def export_runtime(target):
    """Export a snapshot by allowlist. No test inputs, answers, drafts, or host settings."""
    source = MODEL.read_bytes()
    accepted = review(source)
    target.mkdir(parents=True, exist_ok=False)
    for folder in ("model", "hypotheses", "scripts"):
        (target / folder).mkdir()
    (target / "model/Domain.lean").write_bytes(source)
    (target / "hypotheses/changes.json").write_text(
        json.dumps(accepted, ensure_ascii=False, indent=2), encoding="utf-8")
    for path in ("lean-toolchain", "model/Main.lean", "scripts/model_mcp.py", "scripts/validate.py"):
        shutil.copyfile(ROOT / path, target / path)
    for name in {key for change in accepted for key in change["evidence"]}:
        relative = (ROOT / "evidence" / name).resolve().relative_to(ROOT / "evidence")
        dest = target / "evidence" / relative
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / "evidence" / relative, dest)


def result(data, *, error=False):
    return {"content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}],
            "structuredContent": data, "isError": error}


def call(name, args):
    rows = args.get("rows")
    if name == "describe_model":
        if args:
            return result({"error": "invalid_arguments"}, error=True)
    elif (name != "judge_vias" or args.keys() - {"rows", "expected_model_sha256"} or not isinstance(rows, list)
          or not 1 <= len(rows) <= MAX_ROWS
          or not all(isinstance(row, dict) for row in rows)):
        return result({"error": "invalid_arguments"}, error=True)
    try:
        source = MODEL.read_bytes()
        change = review(source)[-1]
        metadata = {key: change[key] for key in ("id", "model_sha256", "scope", "evidence", "unresolved")}
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        return result({"error": "model_or_evidence_invalid"}, error=True)
    data = {"synthetic_only": True, **metadata}
    if name == "describe_model":
        return result(data)
    if args.get("expected_model_sha256", data["model_sha256"]) != data["model_sha256"]:
        return result({"error": "model_version_mismatch"}, error=True)
    try:
        # Preserve every field. In particular, dropping unknown keys can turn a hold into OK.
        answers = predict(source, rows)
    except (OSError, ValueError, subprocess.SubprocessError):
        return result({"error": "lean_execution_failed"}, error=True)
    data["results"] = [{"row": i, "via": row.get("via"), **answer}
                       for i, (row, answer) in enumerate(zip(rows, answers), 1)]
    return result(data)


def rpc_error(identifier, code, message):
    return {"jsonrpc": "2.0", "id": identifier, "error": {"code": code, "message": message}}


def dispatch(request):
    if not isinstance(request, dict) or request.get("jsonrpc") != "2.0" or not isinstance(request.get("method"), str):
        return rpc_error(None, -32600, "Invalid request")
    if "id" not in request:
        return None  # Notifications never execute tools or produce responses.
    identifier, method, params = request["id"], request["method"], request.get("params", {})
    if type(identifier) not in (int, str):
        return rpc_error(None, -32600, "Invalid request")
    if not isinstance(params, dict):
        return rpc_error(identifier, -32602, "Invalid params")
    if method == "initialize":
        version = params.get("protocolVersion")
        payload = {"protocolVersion": version if version in VERSIONS else VERSIONS[0],
                   "capabilities": {"tools": {}}, "instructions": INSTRUCTIONS,
                   "serverInfo": {"name": "domain-model", "version": "0.1.0"}}
    elif method == "ping":
        payload = {}
    elif method == "tools/list":
        payload = {"tools": TOOLS}
    elif method == "tools/call":
        name, args = params.get("name"), params.get("arguments", {})
        if name not in [tool["name"] for tool in TOOLS] or not isinstance(args, dict):
            return rpc_error(identifier, -32602, "Unknown tool or invalid arguments")
        payload = call(name, args)
    else:
        return rpc_error(identifier, -32601, "Method not found")
    return {"jsonrpc": "2.0", "id": identifier, "result": payload}


def unique_object(pairs):
    obj = dict(pairs)
    if len(pairs) != len(obj):
        raise ValueError("duplicate key")
    return obj


def serve():
    for line in sys.stdin.buffer:
        try:
            request = json.loads(line.decode("utf-8"), object_pairs_hook=unique_object)
            json.dumps(request, allow_nan=False, ensure_ascii=False).encode("utf-8")
        except (ValueError, RecursionError):
            response = rpc_error(None, -32700, "Parse error")
        else:
            response = dispatch(request)
        if response is not None:
            print(json.dumps(response, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--config", action="store_true", help="print little_agent mcp.json for this checkout")
    modes.add_argument("--export", type=Path, help="export the accepted runtime into a new directory")
    options = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    if options.export:
        try:
            export_runtime(options.export)
        except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
            parser.error(str(exc))
    elif options.config:
        print(json.dumps(client_config(), ensure_ascii=False, indent=2))
    else:
        serve()
