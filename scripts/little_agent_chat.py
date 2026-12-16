"""Launch a separate Little Agent demo workspace without changing the user's MCP files."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from model_mcp import ROOT, client_config


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="offline ChatSession smoke test, no LLM API")
    parser.add_argument("--agent-python", type=Path, help="Python with little_agent installed")
    args = parser.parse_args()
    interpreter = args.agent_python or (
        ROOT.parent / "little_agent/.venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    )
    # Do not resolve a venv interpreter symlink to the system interpreter.
    interpreter = interpreter.absolute()
    if not interpreter.is_file():
        parser.error("little_agent の Python が見つかりません。--agent-python で指定してください。")
    with TemporaryDirectory(prefix="domain model ") as tmp:
        config = Path(tmp) / "mcp.json"
        config.write_text(json.dumps(client_config(), ensure_ascii=False), encoding="utf-8")
        workspace = Path(tmp) / "workspace" if args.check else ROOT / "local_data/little-agent"
        workspace.mkdir(parents=True, exist_ok=True)
        env = dict(os.environ, LITTLE_AGENT_WORKSPACE=str(workspace),
                   LITTLE_AGENT_MCP_CONFIG=str(config), LITTLE_AGENT_GLOBAL_MCP_CONFIG=str(config),
                   LITTLE_AGENT_REQUIRE_CONFIRMATION="true", LITTLE_AGENT_ENABLE_LOGGING="false",
                   LITTLE_AGENT_WORK_REVIEW="false", LITTLE_AGENT_AGENT="")
        if args.check:
            command = [str(ROOT / "tests/integration/check_little_agent.py"), str(config)]
        else:
            command = ["-m", "little_agent", "chat", "--no-memory"]
        return subprocess.call([str(interpreter), "-I", "-B", "-X", "utf8", *command],
                               env=env, cwd=workspace)


if __name__ == "__main__":
    sys.exit(main())
