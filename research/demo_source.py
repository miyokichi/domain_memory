"""Phase 3D offline synthetic source experiment."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from shutil import copyfile
from tempfile import TemporaryDirectory

from source_reader import ROOT, workbook

LITTLE = (ROOT.parent.parent if ROOT.name == "research" else ROOT.parent) / "little_agent"


def agent_python(little):
    return little / (".venv/Scripts/python.exe" if os.name == "nt" else ".venv/bin/python")


def agent_trials(little, model=None, port=1234):
    env = {k: v for k, v in os.environ.items() if k.upper() in {"SYSTEMROOT", "WINDIR", "PATH"}}
    env.update(TEMP=str(ROOT), TMP=str(ROOT), TMPDIR=str(ROOT), HOME=str(ROOT), USERPROFILE=str(ROOT))
    child = subprocess.run([str(agent_python(little)), "-I", "-B", "-X", "utf8",
                            str(ROOT / "source_agent.py"), str(little), model or "", str(port)],
                           cwd=ROOT, capture_output=True, encoding="utf-8", env=env,
                           timeout=4000 if model else 45)
    if child.returncode:
        raise RuntimeError(child.stderr)
    return json.loads(child.stdout)


def generate(output, model=None, port=1234, saved=None):
    """Copy a closed list of prediction dependencies, never reference labs or grading files."""
    output = output.resolve()
    if not output.is_relative_to(ROOT):
        raise ValueError("choose an unused output directory inside domain_memory")
    original = workbook()
    output.mkdir(parents=True, exist_ok=False)
    with TemporaryDirectory(dir=ROOT) as tmp:
        work = Path(tmp)
        modules = ("demo_source source_reader source_meaning source_agent source_experiment "
                   "demo_semantics semantic_proposal semantic_transfer context_sources context_diff "
                   "replay_handoff handoff eligibility eligibility_evidence eligibility_plan")
        for name in modules.split():
            copyfile(ROOT / (name + ".py"), work / (name + ".py"))
        for name in ("v03d_start/inputs/CD_Records.xlsx", "v03d_start/inputs/frozen_definitions.json",
                     "results/v03b/b3/definitions/lab-D.1.json", "examples/v03d/fixed.json"):
            (work / name).parent.mkdir(parents=True, exist_ok=True)
            copyfile(ROOT / name, work / name)
        if saved:
            copyfile(saved, work / "saved.json")
        env = {k: v for k, v in os.environ.items() if k.upper() in {"SYSTEMROOT", "WINDIR", "PATH"}}
        env.update(TEMP=tmp, TMP=tmp, TMPDIR=tmp, USERPROFILE=tmp, HOME=tmp)
        subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "source_experiment.py",
                        str(output), str(LITTLE), model or "", str(port)], env=env, cwd=work, check=True)
    if workbook() != original:
        raise ValueError("original workbook changed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "results/v03d")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--model", help="preloaded synthetic-only loopback model ID")
    group.add_argument("--replay", type=Path, help="saved *.responses.json")
    parser.add_argument("--port", type=int, default=1234)
    args = parser.parse_args()
    generate(args.output, args.model, args.port, args.replay)
    print(args.output / "manifest.json")
