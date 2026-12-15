"""Create a local stdlib-only environment and verify the development baseline."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import venv

ROOT = Path(__file__).resolve().parent
ENV = ROOT / ".venv"
PYTHON = ENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--research", action="store_true", help="run the archived research suite")
    args = parser.parse_args()
    if sys.version_info < (3, 10):
        raise SystemExit("Python 3.10 or later is required.")
    if not ENV.exists():
        print("Creating a project-local .venv (no packages required)", flush=True)
        venv.EnvBuilder(with_pip=False).create(ENV)
    if not (ENV / "pyvenv.cfg").is_file() or not PYTHON.is_file():
        raise SystemExit("Existing .venv is incomplete. Inspect it before changing anything.")
    workspace = ROOT / "research" if args.research else ROOT
    for command in (["--version"], ["-m", "unittest", "discover", "-s", "tests"], ["demo.py"]):
        run = subprocess.run([str(PYTHON), "-B", "-X", "utf8", *command], cwd=workspace,
                             env={**os.environ, "PYTHONUTF8": "1"})
        if run.returncode:
            raise SystemExit(run.returncode)
    print("Ready: tests and demo passed.")


if __name__ == "__main__":
    main()
