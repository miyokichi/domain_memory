"""Start the independent learning MCP, its local review commands or Little Agent chat."""
import argparse
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
if not __package__:
    sys.path.insert(0, str(ROOT))

from scripts.discovery.common import Problem, decode, obj, require
from scripts.discovery.catalog import catalog, catalog_text, project_path
from scripts.discovery.domain import Domain
from scripts.discovery.materials import receive
from scripts.discovery.mcp import SERVER, serve
from scripts.discovery.present import changes_text, failure, mapping_text, review_text, show_model, show_state, summary

DATA = ROOT / "local_data" / "business"


def database(directory, name):
    return project_path(directory, name)


def client_config(directory, name, python=None, *, confirm=True):
    database(directory, name)
    entry = {"command": python or sys.executable, "cwd": str(ROOT), "timeout": 90,
             "args": ["-I", "-B", "-u", "-X", "utf8", str(Path(__file__).resolve()),
                      "--data-dir", str(directory.resolve()), "--project", name],
             "require_confirmation": confirm}
    return {"mcpServers": {SERVER: entry}}


def read_json(value):
    return decode(sys.stdin.buffer.read(128001) if value == "-" else value)


def verify_local(domain, version, token, spec):
    obj(spec, ("input", "expected"))
    return domain.verify_example(version, token, spec["input"], spec["expected"])


def amend_local(domain, spec):
    obj(spec, ("version", "test", "expected", "source", "quote", "reason"))
    return domain.amend_test(**spec)


def scope_local(domain, key, spec):
    obj(spec, ("reason", "scope"))
    return domain.scope_revision(key, spec["reason"], spec["scope"])


def table_selection(parts):
    require(1 <= len(parts) <= 2 and (len(parts) == 1 or
            (parts[1].isascii() and parts[1].isdigit() and len(parts[1]) <= 3)),
            "usage", "表のs番号と必要なら見出し行番号を指定してください")
    return parts[0], int(parts[1]) if len(parts) == 2 else 1


def suggest_local(domain, parts):
    source, start = table_selection(parts)
    active = domain.inspect()["active"]
    require(active, "no_adopted_model")
    return domain.run_table(version=active["id"], source=source, header_row=start, suggest=True)


def host(args, name):
    interpreter = args.agent_python or (
        ROOT.parent / "little_agent/.venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python"))
    interpreter = interpreter.absolute()
    require(interpreter.is_file(), "little_agent_not_found", "--agent-python で little_agent の Python を指定してください")
    with tempfile.TemporaryDirectory(prefix="domain learning ") as tmp:
        entry = ROOT / "scripts/discovery/host.py"
        mode = "gui" if args.gui else "chat"
        if args.offline:
            mode += "-offline"
        if args.check:
            entry = ROOT / "tests/integration/check_discovery.py"
            mode = "check"
        base = Path(tmp) / "synthetic" if args.check else args.data_dir.resolve()
        return subprocess.call([str(interpreter), "-I", "-B", "-X", "utf8", str(entry), mode,
                                str(base), name, sys.executable], cwd=tmp)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=DATA, help="業務ごとのローカル保存場所")
    parser.add_argument("--project", help="業務名。既定は default。GUI 起動時は省略で選択")
    parser.add_argument("--agent-python", type=Path, help="little_agent の Python")
    parser.add_argument("--offline", action="store_true", help="チャットで外部 LLM を使用しない")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--config", action="store_true", help="この業務用の mcp.json を表示")
    mode.add_argument("--chat", action="store_true", help="little_agent の対話端末")
    mode.add_argument("--gui", action="store_true", help="little_agent のチャット画面")
    mode.add_argument("--check", action="store_true", help="実ホストと接続して再生試験。API 不使用")
    mode.add_argument("--state", action="store_true", help="業務と質問の概要")
    mode.add_argument("--model", action="store_true", help="現在使う規則と引用を表示")
    mode.add_argument("--impact", nargs="?", const="", metavar="VERSION", help="変更内容と過去案件への影響を全件比較")
    mode.add_argument("--projects", nargs="?", const="", metavar="目的", help="業務を端末内で検索")
    mode.add_argument("--source", type=Path, nargs="+", help="指定した資料だけを登録")
    mode.add_argument("--review", nargs="?", const="", metavar="VERSION", help="候補と根拠を確認")
    mode.add_argument("--adopt", nargs=2, metavar=("VERSION", "TOKEN"), help="確認した版を手元に採用")
    mode.add_argument("--verify", nargs=3, metavar=("VERSION", "TOKEN", "JSON"), help="別の入力と正解を手元で検査。- で標準入力")
    mode.add_argument("--retire", nargs=2, metavar=("EXAMPLE", "REASON"), help="理由を残し手元の検査例を終了")
    mode.add_argument("--amend", metavar="JSON", help="不一致の公開試験を原文に基づき訂正して再提出。- で標準入力")
    mode.add_argument("--mapping", nargs="?", const="", metavar="ID", help="列の対応を確認")
    mode.add_argument("--map", metavar="JSON", help="表の列対応を手元で提案。- で標準入力")
    mode.add_argument("--suggest", metavar="TABLE", nargs="+", help="表のs番号と任意の見出し行から列の候補を表示")
    mode.add_argument("--confirm", nargs=2, metavar=("ID", "TOKEN"), help="確認した列の対応で表を試算")
    mode.add_argument("--scope", nargs=2, metavar=("SOURCE", "JSON"), help="改訂の確認範囲を指定")
    mode.add_argument("--dismiss", nargs=2, metavar=("SOURCE", "REASON"), help="旧版の変更が不要な理由を記録")
    mode.add_argument("--withdraw", nargs=2, metavar=("SOURCE", "REASON"), help="資料を撤回")
    mode.add_argument("--correct-input", nargs=2, metavar=("ISSUE", "RUN"), help="同一案件の入力ミスを訂正")
    mode.add_argument("--flag", nargs=3, metavar=("RUN", "CATEGORY", "NOTE"), help="試算への指摘を手元に登録")
    mode.add_argument("--run", metavar="JSON", help="採用版で試算。入力は JSON または - で標準入力")
    mode.add_argument("--reuse", nargs=2, metavar=("SOURCE", "BATCH"), help="同じ列の並びで新しい表を試算")
    mode.add_argument("--history", nargs="?", const="", metavar="ID", help="履歴一覧または特定の記録")
    mode.add_argument("--demo", action="store_true", help="一時領域に合成業務を再現。API 不使用")
    mode.add_argument("--export", type=Path, help="プログラム、説明と合成例だけを新しい ZIP またはディレクトリに出力")
    args = parser.parse_args(argv)
    try:
        if args.export:
            from scripts.discovery.distribution import export
            export(args.export)
            return 0
        if args.demo:
            from scripts.discovery.demo import demonstrate
            demonstrate()
            return 0
        if args.projects is not None:
            print(catalog_text(catalog(args.data_dir, args.projects)))
            return 0
        if args.gui and not args.project:
            from scripts.discovery.window import choose_project
            args.project = choose_project(args.data_dir)
            if not args.project:
                return 0
        name = args.project or "default"
        domain = Domain(database(args.data_dir, name))
        if args.chat or args.gui or args.check:
            return host(args, name)
        if args.config:
            data = client_config(args.data_dir, name)
        elif args.state:
            print(show_state(domain.inspect()))
            return 0
        elif args.model:
            print(show_model(domain.inspect()))
            return 0
        elif args.impact is not None:
            print(changes_text(domain.changes(args.impact)))
            return 0
        elif args.source:
            data = {"received": receive(domain, args.source)}
        elif args.review is not None:
            print(review_text(domain.review(args.review), domain.inspect()))
            return 0
        elif args.adopt:
            data = domain.adopt(*args.adopt)
        elif args.verify:
            version, token, raw = args.verify
            data = verify_local(domain, version, token, read_json(raw))
            if not data["matched"]:
                print(json.dumps(data, ensure_ascii=False, indent=2))
                return 1
        elif args.retire:
            data = domain.retire_example(*args.retire)
        elif args.amend:
            data = amend_local(domain, read_json(args.amend))
            print(summary("propose_model", data))
            return 0
        elif args.mapping is not None:
            print(mapping_text(domain.review_mapping(args.mapping)))
            return 0
        elif args.suggest:
            data = suggest_local(domain, args.suggest)
            if data["status"] == "awaiting_mapping":
                data.update(domain.review_mapping(data["id"]))
            print(summary("run_table", data))
            return 0
        elif args.map:
            value = obj(read_json(args.map), ("source", "columns"), ("key", "item_columns", "header_row"))
            active = domain.inspect()["active"]
            require(active, "no_adopted_model")
            data = domain.run_table(version=active["id"], **value)
            print(mapping_text(domain.review_mapping(data["id"])))
            return 0
        elif args.confirm:
            print(summary("run_table", domain.confirm_mapping(*args.confirm)))
            return 0
        elif args.scope:
            data = scope_local(domain, args.scope[0], read_json(args.scope[1]))
        elif args.dismiss:
            data = domain.dismiss_revision(*args.dismiss)
        elif args.withdraw:
            data = domain.withdraw(*args.withdraw)
        elif args.correct_input:
            data = domain.correct_input(*args.correct_input)
        elif args.flag:
            data = domain.flag(*args.flag)
        elif args.run:
            inputs = read_json(args.run)
            active = domain.inspect()["active"]
            require(active, "no_adopted_model")
            print(summary("run_case", domain.run_case(version=active["id"], inputs=inputs)))
            return 0
        elif args.reuse:
            active = domain.inspect()["active"]
            require(active, "no_adopted_model")
            print(summary("run_table", domain.run_table(
                version=active["id"], source=args.reuse[0], reuse=args.reuse[1])))
            return 0
        elif args.history is not None:
            data = domain.history(args.history)
        else:
            serve(domain)
            return 0
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0
    except Problem as exc:
        parser.error(failure(exc.report()))
    except (OSError, sqlite3.Error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    sys.exit(main())
