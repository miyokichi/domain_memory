"""A constrained Little Agent LLM adapter. Only one business action per user turn.

The host still executes the tools over stdio. Only the learner prompt goes to the
provider. Messages from other sessions, tools, directories and host logs are excluded.
"""
from little_agent.messages import Message
from little_agent.session import ChatSession
from little_agent.tools.base import ToolRegistry

from . import composition
from .common import Problem, decode, obj, require, text
from .learner import ARG_KEYS, normalize_submission, parse_action, prompt
from .matching import table_prompt, verify_selection
from .mcp import SERVER
from .present import failure, summary

MAX_TASK_BYTES = 128000


def _answer(message):
    return {"content": message, "tool_calls": []}


class StudyAdapter:
    def __init__(self, provider):
        self.provider = provider

    def begin(self, request, progress, table=None, guide=None):
        self.request = request
        self.table = table
        self.guide = guide
        self.outline = None
        self.progress = progress or (lambda message: None)
        self.state = self.action = self.outcome = None
        self.count = 0

    def _tool(self, name, arguments):
        return {"content": "", "tool_calls": [
            {"id": f"study_{self.count}", "name": f"mcp__{SERVER}__{name}", "arguments": arguments}
        ]}

    def complete(self, model, messages, tools):
        if not tools.names():
            return _answer('{"skills":[]}')
        if messages[-1].role == "user":
            return self._tool("inspect_domain", {"table": self.table[0]} if self.table else {})
        require(messages[-1].role == "tool", "unexpected_host_message")
        _, _, line = messages[-1].content.partition("\n")
        if not line.startswith(("OK: ", "ERROR: ")):
            return _answer("MCP の応答を受信できません。処理を中断しました。")
        data = decode(line.partition(": ")[2])
        if self.state is None:
            if "error" in data:
                return _answer(failure(data))
            self.state = data
            if self.guide:
                return self._guided(model)
            return self._learn(model)
        self.outcome = data
        checks = data.get("checks", {})
        rejected = data if "error" in data else checks if checks.get("passed") is False else None
        if not self.guide and rejected and self.count < 2 and rejected.get("error") not in ("store_unavailable", "history_changed"):
            return self._learn(model, {"previous": self.action, "report": rejected})
        result = summary(self.action["action"], data)
        if data.get("status") == "candidate":
            result = self.action["arguments"]["model"]["purpose"] + "\n" + result
        return _answer(result)

    def _guided(self, model):
        def ask(instructions, task):
            require(len(task.encode("utf-8")) <= MAX_TASK_BYTES, "context_too_large")
            self.count += 1
            result = self.provider.complete(model, [Message(role="system", content=instructions),
                                                   Message(role="user", content=task)], ToolRegistry())
            require(isinstance(result, dict), "invalid_draft")
            return text(result.get("content"), "response", 180000)
        try:
            current = composition.stamp(self.state)
            if self.guide["action"] == "outline":
                self.progress("項目と処理の単位を検討しています。")
                raw = ask(*composition.outline_prompt(self.state, self.request))
                plan, _ = composition.parse_plan(raw)
                self.outline = (plan, current)
                return _answer(composition.describe(plan, self.state))
            if self.guide["action"] == "repair":
                review = self.guide["review"]
                require(self.state.get("pending", {}).get("id") == review["version"] and
                        self.guide["stamp"] == current, "stale_candidate")
                focus = self.guide["focus"]
                self.progress("公開試験を固定し、根拠と式を再照合しています。")
                raw = ask(*composition.repair_query(review, focus))
                self.action = composition.corrected(review, raw, focus)
                if self.action["action"] == "explain":
                    return _answer(summary("explain", self.action["arguments"]))
                return self._tool(self.action["action"], self.action["arguments"])
            require(self.guide["stamp"] == current, "stale_outline")
            plan = self.guide["plan"]
            queries, meta = composition.requests(self.state, plan)
            self.progress("入力項目に基づいて処理を提案します。")
            formula = composition.read_part(ask(*queries[0]), "formula")
            cases = {}
            if "question" not in formula:
                self.progress("処理案を見せず、原文から検査例を作ります。")
                cases = composition.read_part(ask(*queries[1]), "examples")
            self.action = composition.submission(plan, meta, formula, cases)
            return self._tool(self.action["action"], self.action["arguments"])
        except Problem as exc:
            return _answer("項目からの作成を保留しました。\n" + failure(exc.report()))
        except (RuntimeError, OSError, TimeoutError, ValueError, KeyError, TypeError):
            return _answer("回答を読み取れませんでした。資料と採用版は手元に残っています。")

    def _learn(self, model, retry=None):
        while self.count < 2:
            self.outcome = self.action = None
            system, task = (table_prompt(self.state, self.request, self.table, retry) if self.table
                            else prompt(self.state, self.request, retry))
            require(len(task.encode("utf-8")) <= MAX_TASK_BYTES, "context_too_large")
            self.count += 1
            if retry:
                self.progress("検査結果を受けて一度だけ再提出します。\n" + failure(retry["report"]))
            else:
                self.progress("資料と採用版を照合しています。")
            try:
                response = self.provider.complete(model, [
                    Message(role="system", content=system), Message(role="user", content=task)
                ], ToolRegistry())
            except (RuntimeError, OSError, TimeoutError, ValueError, KeyError):
                return _answer("設定先の LLM が応答できませんでした。資料と採用版は手元に残っています。")
            try:
                require(isinstance(response, dict), "invalid_draft")
                raw = text(response.get("content"), "response", 180000)
                original = parse_action(raw)
                action = normalize_submission(original)
                if action != original:
                    self.progress("完全に重複した出典をまとめて検査します。" if action["action"] == "ask_user" else
                                  "候補内に入っていた試験・回答などを提出欄に移して検査します。内容は変えていません。")
                name, args = action["action"], action["arguments"]
                if self.table:
                    verify_selection(action, self.table, self.state["active"])
                if retry and retry.get("previous", {}).get("action") == "ask_user":
                    require(name in ("ask_user", "explain"), "question_needs_answer")
                if name == "explain":
                    obj(args, ("message",))
                    text(args["message"], "message", 2400)
                    return _answer(summary(name, args))
                # Unlike the standalone MCP manual calculator, chat always needs a source.
                if name == "run_case":
                    require(ARG_KEYS[name] <= args.keys(), "missing_action_fields",
                            ", ".join(sorted(ARG_KEYS[name] - args.keys())))
                self.action = action
                return self._tool(name, args)
            except Problem as exc:
                retry = {"report": exc.report()}
        return _answer("応答の形式を確認できませんでした。採用版は変更していません。")


class StudySession(ChatSession):
    """Direct user statements are distinct from documents relayed through an MCP client."""
    def __init__(self, agent, domain):
        super().__init__(agent)
        self.domain = domain
        self.last_review = None
        self.last_mapping = None
        self.can_adopt = False
        self.outline = None

    def send(self, text, on_progress=None):
        return self.study(text, on_progress=on_progress, save=True)

    def study(self, request, on_progress=None, *, save=False, table=None, guide=None):
        if self.agent.llm.provider is None:
            return "オフラインのため送信・保存しません。/model、/mapping、/reuse など手元の操作を使えます。"
        try:
            self.last_review = self.last_mapping = None
            self.can_adopt = False
            if save:
                self.domain.source("対話", request, "user")
            self.agent.llm.begin(request, on_progress, table, guide)
            result = super().send(request, on_progress=on_progress)
            if guide and guide["action"] == "outline":
                self.outline = self.agent.llm.outline
            return result
        except Problem as exc:
            return "処理を保留しました。\n" + failure(exc.report())
