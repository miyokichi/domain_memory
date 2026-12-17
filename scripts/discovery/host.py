"""Run inside Little Agent's interpreter. Import only its configured model, never its other workspaces."""
from pathlib import Path
import sqlite3
import sys
import tempfile

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from little_agent.agents import AgentProfile
from little_agent.commands import BuiltinCommand, CommandContext, CommandRegistry, DispatchResult
from little_agent.config import AgentConfig
from little_agent.control import StopController
from little_agent.factory import build_agent
from little_agent.mcp.manager import McpManager

from scripts import business
from scripts.discovery.bridge import StudyAdapter, StudySession
from scripts.discovery.catalog import catalog, catalog_text
from scripts.discovery.common import Problem, decode, encode, require
from scripts.discovery.domain import Domain
from scripts.discovery.materials import receive
from scripts.discovery.mcp import SERVER, SCHEMAS
from scripts.discovery.present import changes_text, failure, mapping_text, review_text, show_model, show_state, summary

NOTICE = ("資料と発言は選んだ業務に保存します。通常の送信と /learn で、その業務の資料・対話・モデルを "
          "little_agent の設定先へ送信します。/match は見出しと採用版（引用・試験含む）を送ります。1送信につき最大2回です。"
          "送信できる内容だけを登録してください。")
INTENT = "この資料から、次の案件で使えるように業務を学習してください。不確かな点があれば質問してください。"
LOCAL_NOTICE = "オフライン　外部送信なし。手元の資料登録・モデル確認・表の試算を利用できます。"


def commands(workspace):
    registry = CommandRegistry(workspace / "commands", workspace / "global_commands")
    # Do not expose directory, agent, custom command or memory switching from this window.
    registry.builtins = {k: v for k, v in registry.builtins.items() if k in ("help", "exit", "clear", "quit")}
    registry.aliases = {k: v for k, v in registry.aliases.items() if v in registry.builtins}

    def local(name, description, callback):
        def handle(ctx, arg):
            try:
                return DispatchResult(output=callback(ctx.session, arg.strip()))
            except Problem as exc:
                return DispatchResult(output="処理を保留しました。\n" + failure(exc.report()))
            except (OSError, sqlite3.Error) as exc:
                return DispatchResult(output="保存先か資料を確認してください。\n" + str(exc))
        registry.builtins[name] = BuiltinCommand(name, description, handle)

    def review(session, arg):
        session.last_review = None
        session.can_adopt = False
        info = session.domain.review(arg)
        result = review_text(info, session.domain.inspect())
        if info["current"] and info["report"]["passed"]:
            session.last_review = info["version"], info["token"]
            session.can_adopt = info["independent"]["ready"]
        return result

    def adopt(session, arg):
        parts = tuple(arg.split())
        require(len(parts) == 2 and parts == session.last_review,
                "review_token_mismatch", "先に /review で候補を確認してください")
        data = session.domain.adopt(*parts)
        session.last_review = None
        return f"{data['version']} を手元の試算に採用しました。新しい案件を入力できます。"

    def verify(session, arg):
        require(session.last_review, "review_token_mismatch", "先に /review を開いてください")
        result = business.verify_local(session.domain, *session.last_review, decode(arg))
        label = "一致" if result["matched"] else "不一致"
        return f"{result['id']}　{label}　{encode(result['actual'])}\n" + review(session, "")

    def amend(session, arg):
        result = business.amend_local(session.domain, decode(arg))
        session.last_review = None
        session.can_adopt = False
        return summary("propose_model", result)

    def mapping(session, arg):
        session.last_mapping = None
        info = session.domain.review_mapping(arg)
        session.last_mapping = info["id"], info["token"]
        return mapping_text(info)

    def match(session, arg):
        return session.study("この表の列と業務の項目を対応付けてください。",
                             table=business.table_selection(arg.split()))

    def suggest(session, arg):
        session.last_mapping = None
        data = business.suggest_local(session.domain, arg.split())
        if data["status"] == "awaiting_mapping":
            info = session.domain.review_mapping(data["id"])
            session.last_mapping = info["id"], info["token"]
            data.update(info)
        return summary("run_table", data)

    def map_table(session, arg):
        value = decode(arg)
        require(type(value) is dict and {"source", "columns"} <= value.keys() and
                value.keys() <= {"source", "columns", "key", "item_columns", "header_row"}, "invalid_column_mapping")
        active = session.domain.inspect()["active"]
        require(active, "no_adopted_model")
        candidate = session.domain.run_table(version=active["id"], **value)
        return mapping(session, candidate["id"])

    def confirm(session, arg):
        parts = tuple(arg.split())
        require(len(parts) == 2 and parts == session.last_mapping,
                "review_token_mismatch", "先に /mapping を開いてください")
        data = session.domain.confirm_mapping(*parts)
        session.last_mapping = session.last_review = None
        return summary("run_table", data)

    def resolve(session, arg, action):
        parts = arg.split(maxsplit=1)
        require(len(parts) == 2, "usage", "対象の番号と理由または確認範囲を入力します")
        if action == "retire":
            result = session.domain.retire_example(*parts)
        elif action == "scope":
            result = business.scope_local(session.domain, parts[0], decode(parts[1]))
        else:
            result = session.domain.dismiss_revision(*parts)
        session.last_review = None
        return "手元で記録しました　" + encode(result)

    def source(session, arg):
        names = receive(session.domain, [Path(arg.strip('"'))])
        session.last_review = None
        return f"資料を登録しました　{names[0][1]} {names[0][0]}\n/learn で学習を始められます。"

    def withdraw(session, arg):
        parts = arg.split(maxsplit=1)
        require(len(parts) == 2, "usage", "/withdraw s番号 理由")
        ref = session.domain.withdraw(*parts)
        session.last_review = None
        return f"{ref['source']} を撤回しました。この資料に依存する版の計算は保留します。"

    def correct(session, arg):
        parts = arg.split()
        require(len(parts) == 2, "usage", "/correct i番号 u番号")
        data = session.domain.correct_input(*parts)
        return (f"{data['issue']} を入力の誤りとして {data['replacement']} に関連付けました。規則は保持します。\n"
                f"訂正後　{data['confirmed_run']}　{encode(data['output'])}")

    def reuse(session, arg):
        parts = arg.split()
        require(len(parts) == 2, "usage", "/reuse 新しい表のs番号 以前のb番号")
        active = session.domain.inspect()["active"]
        require(active, "no_adopted_model")
        return summary("run_table", session.domain.run_table(
            version=active["id"], source=parts[0], reuse=parts[1]))

    local("source", "資料を追加　/source ファイルパス", source)
    local("learn", "登録済み資料で学習を依頼　/learn [目的]", lambda s, a: s.study(a or INTENT))
    local("state", "登録資料、質問、採用版を表示", lambda s, a: show_state(s.domain.inspect()))
    local("model", "採用済みの業務モデルと根拠を表示", lambda s, a: show_model(s.domain.inspect()))
    local("impact", "モデルの変更と過去案件への影響を確認　/impact [p番号]",
          lambda s, a: changes_text(s.domain.changes(a)))
    local("history", "履歴を表示　/history [記録ID]", lambda s, a: encode(s.domain.history(a)))
    local("review", "候補と根拠を確認　/review [p番号]", review)
    local("amend", "不一致の公開試験の正解を訂正　/amend JSON　訂正内容は履歴に残ります", amend)
    local("test", '別の例を保存・検査　/test {"input":{...},"expected":値}', verify)
    local("retire", "検査例の終了　/retire v番号 理由", lambda s, a: resolve(s, a, "retire"))
    local("mapping", "表の列対応を確認　/mapping [m番号]", mapping)
    local("match", "見出しと採用版を送信し対応を提案　/match s番号 [見出し行番号]", match)
    local("suggest", "送信せずに列の候補を表示　/suggest s番号 [見出し行番号]", suggest)
    local("map", "表の列対応を手元で指定　/map JSON", map_table)
    local("confirm", "表示した列の対応を確認して実行　/confirm m番号 確認文字列", confirm)
    local("scope", '改訂の対象　/scope s番号 {"scope":{...},"reason":"根拠"}', lambda s, a: resolve(s, a, "scope"))
    local("dismiss", "変更不要を記録　/dismiss s番号 理由", lambda s, a: resolve(s, a, "dismiss"))
    local("adopt", "表示して確認した候補を採用　/adopt p番号 確認文字列", adopt)
    local("withdraw", "資料の撤回　/withdraw s番号 理由", withdraw)
    local("correct", "入力ミスとして訂正　/correct i番号 再計算したu番号", correct)
    local("reuse", "同じ並びの新しい表をオフライン試算　/reuse s番号 b番号", reuse)
    local("projects", "業務を端末内で検索　/projects [依頼文]",
          lambda s, a: catalog_text(catalog(s.domain.journal.path.parent.parent, a)))

    def switch(ctx, arg):
        try:
            return DispatchResult(output=ctx.activate(arg.strip()))
        except Problem as exc:
            return DispatchResult(output="切り替えを保留しました。\n" + failure(exc.report()))
        except (OSError, sqlite3.Error, RuntimeError):
            return DispatchResult(output="業務を開けません。保存先か接続を確認してください。")

    registry.builtins["switch"] = BuiltinCommand("switch", "業務を選択または新規作成　/switch 業務名", switch)
    return registry


class Host:
    def __init__(self, directory, name, python, provider=None, *, offline=False):
        self.directory, self.name = Path(directory), name
        self.domain = Domain(business.database(self.directory, name))
        self.python = python
        self.provider = provider
        self.offline = offline
        self.temp = tempfile.TemporaryDirectory(prefix="study ")
        self.workspace = Path(self.temp.name)
        self.manager = None
        self.stop = StopController("<ctrl>+<alt>+q")

    def create(self, confirm):
        session = self._connect(confirm)
        ctx = CommandContext(session, commands(self.workspace), active_agent=self.name)

        def activate(name):
            if name == self.name:
                return f"現在の業務は「{name}」です。"
            # Build and verify a completely new agent and stdio process first.
            # A failed switch must leave the current session and its MCP usable.
            fresh = Host(self.directory, name, self.python, self.provider, offline=self.offline)
            fresh.stop = self.stop
            try:
                new_session = fresh._connect(confirm)
                registry = commands(fresh.workspace)
                state = fresh.domain.inspect()
            except Exception:
                fresh.close()
                raise
            self.close()
            self.name, self.domain = name, fresh.domain
            self.offline = fresh.offline
            self.temp, self.workspace, self.manager = fresh.temp, fresh.workspace, fresh.manager
            ctx.session, ctx.registry, ctx.active_agent = new_session, registry, name
            return f"業務を「{name}」に切り替えました。\n" + show_state(state)

        ctx.activate = activate
        return ctx

    def _connect(self, confirm):
        cfg_path = self.workspace / "mcp.json"
        cfg_path.write_text(encode(business.client_config(self.directory, self.name, self.python,
                                                          confirm=False)), encoding="utf-8")
        real = AgentConfig.from_env() if self.provider is None and not self.offline else None
        if real and not real.openai_api_key:
            self.offline, real = True, None
        config = AgentConfig(
            model=real.model if real else "replay", workspace=self.workspace,
            openai_api_key=real.openai_api_key if real else None,
            openai_base_url=real.openai_base_url if real else "https://example.invalid",
            api_mode=real.api_mode if real else "responses", llm_timeout_seconds=900,
            require_confirmation=True, enable_logging=False, enable_work_review=False,
            enable_auto_learning=False, max_delegation_depth=0, max_tool_steps=6,
            agents_dir=self.workspace / "agents", commands_dir=self.workspace / "commands",
            global_commands_dir=self.workspace / "global_commands", mcp_config_paths=(cfg_path,))
        self.manager = McpManager.from_config(config)
        profile = AgentProfile(name=SERVER, dir=self.workspace, library_dir=self.workspace,
                               skills=[], skill_dirs=(), core_tools=[], mcp_servers=[SERVER])
        agent = build_agent(config, profile, confirm, self.stop,
                            mcp=self.manager.view(profile.mcp_selection()))
        required = {f"mcp__{SERVER}__{key}" for key in SCHEMAS}
        require({s for s in agent.tools.names() if s.startswith("mcp__")} == required,
                "MCP に接続できません。Python と保存先を確認してください")
        agent.llm = StudyAdapter(None if self.offline else self.provider or agent.llm)
        return StudySession(agent, self.domain)

    def close(self):
        if self.manager is not None:
            self.manager.close()
            self.manager = None
        self.temp.cleanup()


def main(mode, directory, name, python):
    host = Host(directory, name, python, offline=mode.endswith("-offline"))
    if mode.startswith("gui"):
        from scripts.discovery.window import launch
        return launch(host)
    try:
        from little_agent.cli import _repl
        ctx = host.create(lambda *_: False)
        notice = LOCAL_NOTICE if host.offline else NOTICE
        print(f"Domain Memory　業務 {name}\n{notice}\n/source パス で資料を登録、/state で状況、/help で一覧")
        _repl(ctx)
    except Problem as exc:
        print(failure(exc.report()), file=sys.stderr)
        return 2
    finally:
        host.close()
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
