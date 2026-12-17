from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import unittest

from scripts.discovery.distribution import export


class DistributionTests(unittest.TestCase):
    def test_export_isolated_from_project_data_and_wont_overwrite(self):
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            folder, target = base / "配布 用", base / "module.zip"
            export(folder)
            export(target)
            for item in (folder, target):
                with self.assertRaises(FileExistsError):
                    export(item)
            with ZipFile(target) as archive:
                names = set(archive.namelist())
                self.assertEqual(names, {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()})
                self.assertIn("scripts/business.py", names)
                self.assertIn("docs/business.md", names)
                self.assertTrue(all(n.startswith(("scripts/", "examples/discovery/", "tests/integration/",
                                                  "docs/")) or n in ("README.md", "DomainMemory.cmd") for n in names))
                self.assertTrue(all(n.endswith((".py", ".md", ".csv", ".cmd", ".json")) for n in names))
                self.assertFalse(any(t in n for t in ("research", "logs", "local_data", "config", "mcp.json")
                                     for n in names))
                other = base / "展開"
                archive.extractall(other)
            for root in (folder, other):
                cmd = [sys.executable, "-I", "-B", "-X", "utf8", "scripts/business.py"]
                demo = subprocess.run([*cmd, "--demo"], cwd=root, text=True, encoding="utf-8", timeout=15,
                                      check=True, capture_output=True)
                self.assertIn("保存された旧結果 4 → 更新後 5", demo.stdout)
                self.assertFalse((root / "local_data").exists())
                source = subprocess.run([*cmd, "--project", "教室", "--source", "examples/discovery/folio-1.md"],
                                        cwd=root, text=True, encoding="utf-8", timeout=15, capture_output=True, check=True)
                self.assertIn("s1", source.stdout)
                self.assertTrue((root / "local_data/business/教室/journal.sqlite3").is_file())
