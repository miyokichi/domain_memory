"""Build a clean install directory from an explicit allowlist of this runtime's files."""
from pathlib import Path
import shutil
from zipfile import ZipFile, ZIP_DEFLATED

from .common import require
from .materials import ROOT

MODULES = (
    "challenges", "composition", "issue_form", "outline_form",
    "independent", "revisions", "concepts", "hypotheses", "formation", "catalog", "grounding", "matching", "selector",
    "__init__", "common", "engine", "verify", "journal", "domain", "learner", "mcp", "materials",
    "present", "tables", "demo", "bridge", "host", "window", "distribution", "impact", "example_form", "table_form",
)
FILES = (
    "DomainMemory.cmd", "scripts/business.py", "scripts/table_xlsx.py",
    "tests/integration/check_discovery.py", "tests/integration/check_business_gui.py",
    *(f"scripts/discovery/{name}.py" for name in MODULES),
    *(f"examples/discovery/{name}-1.md" for name in ("folio", "market", "route", "proof")),
    "examples/discovery/folio.json", "examples/discovery/proof.json", "examples/discovery/operator.json",
    *(f"examples/discovery/incoming/{name}.csv" for name in ("folio", "market", "route")),
)


def export(target):
    """Never copy data directories, config, caches, credentials, logs or evaluation files."""
    target = Path(target)
    guide = "docs/business.md"
    inputs = [(p, ROOT / p) for p in (*FILES, guide)]
    inputs.append(("README.md", ROOT / guide))
    for _, path in inputs:
        require(path.is_file() and path.resolve().is_relative_to(ROOT), "missing_runtime_file", path.name)
    if target.suffix.lower() == ".zip":
        target.parent.mkdir(parents=True, exist_ok=True)
        with ZipFile(target, mode="x", compression=ZIP_DEFLATED) as archive:
            for name, path in inputs:
                archive.write(path, name)
    else:
        target.mkdir(parents=True, exist_ok=False)
        for name, path in inputs:
            (target / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target / name)
