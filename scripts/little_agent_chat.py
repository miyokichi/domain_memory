"""Launch a separate Little Agent demo workspace without changing the user's MCP files."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

if __package__:
    from . import model_mcp as server
else:
    import model_mcp as server
ROOT = server.ROOT
inspection = server.inspection


def receive(path, workspace):
    if not inspection.safe_name(path.name) or not path.is_file():
        raise ValueError("合成 .xlsx ファイルを指定してください。")
    with path.open("rb") as stream:
        data = stream.read(inspection.MAX_BYTES + 1)
    inspection.read_inspections(data)
    dest = workspace / path.name
    try:
        with dest.open("xb") as stream:
            stream.write(data)
    except FileExistsError:
        if dest.is_symlink() or not dest.is_file() or dest.stat().st_size != len(data) or dest.read_bytes() != data:
            raise ValueError(f"{path.name} は受取済みです。新しい版には別の名前を付けてください。")
    return dest.name


def offline(base, names, date):
    """A deterministic local path when chat is unavailable."""
    server.DATA_DIR = base
    for filename in names:
        args = {"filename": filename}
        if date is not None:
            args["inspection_date"] = date
        result = server.call("judge_workbook", args)
        data = result["structuredContent"]
        if result["isError"]:
            raise SystemExit(f"{filename}  判定失敗  {data['error']}")
        print(f"\n{filename}  合成試算 {data['id']}  " +
              ("追補前" if date is None else date or "検査日不明"))
        for row in data["results"]:
            raw, refs = row["input"], row["cells"]
            field = "measured_diameter_nm" if "measured_diameter_nm" in refs else "measured_diameter"
            unit = raw.get("unit", "nm" if field.endswith("_nm") else "単位未確認")
            measured = f"{raw[field]} {unit}" if field in raw else "実測なし"
            if row.get("correction"):
                measured += f" → 訂正 {row['correction']['nm']} nm（{row['correction']['evidence']}）"
            print(f"{raw['via']}  {raw.get('category', '区分不明')}  "
                  f"{row['sheet']}!{refs.get(field, '欄なし')}  {measured}  "
                  f"{row['status']}  {row.get('rule') or row.get('reason')}  {row['case_id']}")
        print(f"原票 SHA-256  {data['sha256']}")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="offline ChatSession smoke test, no LLM API")
    mode.add_argument("--gui", action="store_true", help="open little_agent's chat window")
    mode.add_argument("--offline", action="store_true", help="judge locally without little_agent or a remote LLM")
    parser.add_argument("--date", help="inspection date YYYY-MM-DD for --offline")
    parser.add_argument("--pick", action="store_true", help="choose a synthetic .xlsx before launch")
    parser.add_argument("--data-dir", type=Path, default=inspection.DEFAULT_DATA)
    parser.add_argument("files", nargs="*", type=Path, help="synthetic .xlsx files to copy into the inbox")
    parser.add_argument("--agent-python", type=Path, help="Python with little_agent installed")
    args = parser.parse_args()
    if args.date is not None and not args.offline:
        parser.error("--date は --offline 専用です。チャットでは依頼に検査日を含めてください。")
    if args.check and (args.files or args.pick):
        parser.error("--check は付属の合成票だけで実行します。")
    if args.pick:
        from tkinter.filedialog import askopenfilenames
        selected = askopenfilenames(title="合成検査票を選択", filetypes=[("Excel", "*.xlsx")],
                                    initialdir=str(ROOT / "examples/inspection"))
        if not selected:
            return 0
        args.files.extend(map(Path, selected))
    interpreter = args.agent_python or (
        ROOT.parent / "little_agent/.venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    )
    # Do not resolve a venv interpreter symlink to the system interpreter.
    interpreter = interpreter.absolute()
    if not args.offline and not interpreter.is_file():
        parser.error("little_agent の Python が見つかりません。--agent-python で指定してください。")
    with TemporaryDirectory(prefix="domain model ") as tmp:
        base = Path(tmp) / "data" if args.check else args.data_dir.resolve()
        inbox = inspection.inbox(base)
        samples = ROOT / "examples/inspection"
        try:
            files = args.files or ([] if inspection.available(base) else sorted(samples.glob("inspection-?.xlsx")))
            for file in files:
                print("合成票を受領", receive(file, inbox), flush=True)
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
        if args.offline:
            return offline(base, [f.name for f in files] or inspection.available(base), args.date)
        # Host instructions and skills must never be loaded from the document inbox.
        workspace = Path(tmp) / "workspace"
        workspace.mkdir()
        config = Path(tmp) / "mcp.json"
        config.write_text(json.dumps(server.client_config(base), ensure_ascii=False), encoding="utf-8")
        agents = Path(tmp) / "agents"
        (agents / "inspection").mkdir(parents=True)
        (agents / "inspection/agent.json").write_text(json.dumps({
            "name": "inspection", "skills": [], "core_tools": [], "mcp_servers": ["domain_model"],
            "max_tool_steps": 12, "require_confirmation": True}), encoding="utf-8")
        env = dict(os.environ, LITTLE_AGENT_WORKSPACE=str(workspace),
                   LITTLE_AGENT_MCP_CONFIG=str(config), LITTLE_AGENT_GLOBAL_MCP_CONFIG=str(config),
                   LITTLE_AGENT_REQUIRE_CONFIRMATION="true", LITTLE_AGENT_ENABLE_LOGGING="false",
                   LITTLE_AGENT_WORK_REVIEW="false", LITTLE_AGENT_AGENT="inspection",
                   LITTLE_AGENT_HOOK_SETTINGS="", LITTLE_AGENT_AGENTS_DIR=str(agents))
        if args.check:
            command = [str(ROOT / "tests/integration/check_little_agent.py"), str(config)]
        else:
            print(f"受取フォルダ {inbox}\n合成票専用。「受取済みの検査票を判定して」と入力してください。", flush=True)
            command = ["-m", "little_agent", "gui" if args.gui else "chat", "--no-memory"]
        return subprocess.call([str(interpreter), "-I", "-B", "-X", "utf8", *command],
                               env=env, cwd=workspace)


if __name__ == "__main__":
    sys.exit(main())
