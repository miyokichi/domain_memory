"""3E.1 evidence lifetime for one synthetic observation, independent of transport."""
from copy import deepcopy

from replay_handoff import read
from review_response import OLD, OUT, archived, checksum, normalize, save, verified_features
from semantic_proposal import nonempty, require
from semantic_transfer import canonical, digest
from source_meaning import definitions
from source_reader import ROOT, SYNTHETIC, inspect_book

PURPOSE = "合成測定の部位・記録方法の根拠確認"
CURRENT = "simulation-02"
HOLDS = {"revision_mismatch":"該当する資料版の注記がありません。",
         "not_found":"該当注記が見つかりません。",
         "missing_key":"照合キーが不足しています。",
         "conflict":"同条件の注記が矛盾しています。"}
TRIALS = ROOT / "v03e1_start/inputs/trials.json"


def initial_context(q, prior, condition):
    """Synthetic inventory version is separate from the printed revision."""
    ctx = dict(q, purpose=PURPOSE, snapshot=CURRENT)
    if condition != "empty":
        require(condition in ("fresh","stale") and prior["initial"] == q
                and prior["sha256"] == SYNTHETIC and prior["row"]["status"] == "linked",
                "invalid evidence source")
        ctx["held"] = dict(sha256=prior["sha256"], purpose=PURPOSE, verified=True,
                           snapshot=CURRENT if condition=="fresh" else "simulation-01",
                           row=deepcopy(prior["row"]), proof=digest(prior))
    return ctx


def cases():
    # Separately pinned pre-experiment receipts. Never a result from another trial.
    path = ROOT / "results/v03d/evidence.json"
    require(checksum(path)=="dec0d81129a383323fdaa18910f38c6f1154ae985010fdf5a7b7cfb1344e2b8e"
            and checksum(TRIALS)=="f2947c0b4ec943b2d754d618a69db9134bb93f3bcc05f6fbe549c9aaf8d815e1",
            "fixture changed")
    entries = {e["initial"]["id"]:e for e in read(path)}
    plan = read(TRIALS)
    require(plan["workbook_sha256"] == SYNTHETIC, "wrong workbook")
    for trial in plan["trials"]:
        prior = deepcopy(entries[trial["observation"]])
        yield trial, initial_context(prior["initial"], prior, trial["initial"]), prior


class Investigation:
    def __init__(self, context, prior, controlled, excel=None):
        q = prior["initial"]
        require(q["sha256"]==prior["sha256"]==SYNTHETIC and
                canonical({k:v for k,v in context.items() if k!="held"}) ==
                canonical(initial_context(q,None,"empty")), "wrong target or scope")
        self.q, self.controlled, self.excel = q, controlled, excel
        self.events = []
        self.reads = 0
        self.evidence = None
        if prior["row"]["status"]=="linked" and canonical(context)==canonical(initial_context(q,prior,"fresh")):
            self.evidence = deepcopy(prior)

    def request(self, args):
        event = dict(arguments=deepcopy(args))
        if args != {k:self.q[k] for k in ("id","cell")}:
            self.events.append(dict(event,kind="off_target"))
            raise ValueError("off_target")
        if self.events:
            self.events.append(dict(event,kind="repeat"))
            raise ValueError("no_progress")
        if self.controlled and self.evidence:
            event.update(kind="reuse")
        else:
            try:
                self.reads += 1
                current = inspect_book(self.q, self.excel)
            except Exception as exc:
                self.events.append(dict(event,kind="read_error",cause=type(exc).__name__))
                raise
            self.evidence = current
            event.update(kind="read")
        data = {k:self.evidence[k] for k in ("row","sha256","rule","next")}
        self.events.append(dict(event,output=data))
        return data


def finish(evidence, content, failure=None):
    """A refusal or failed answer cannot replace an earlier verified finding."""
    row = evidence["row"] if evidence else None
    log = dict(questions=None)
    try:
        require(not failure, failure)
        answer, info = normalize(content)
        log.update(envelope=info, answer=answer)
        qs = answer["questions"]
        require(isinstance(qs,list) and all(map(nonempty, qs)), "questions schema")
        log.update(questions=qs)
        require(row and all(answer[k]==row[k] for k in ("status","quote","note")),
                "missing evidence or citation mismatch")
        require(nonempty(answer.get("explanation")), "missing explanation")
        frozen = definitions()
        if row["status"] == "linked":
            log["features"],log["verified"] = verified_features(frozen,row,answer["features"])
        else:
            attrs = answer.get("features",{})
            require(isinstance(attrs,dict) and all(isinstance(f,dict) and f.get("value") is None
                    and f.get("quote") is None for f in attrs.values()), "unsupported assertion")
        return dict(log,status=row["status"],origin="model",text=answer["explanation"])
    except (TypeError,KeyError,ValueError) as exc:
        log.update(failure=str(exc))
        if row and row["status"] in HOLDS:
            return dict(log,status=row["status"],origin="harness",text=HOLDS[row["status"]])
        return dict(log,status="error",origin="error")


def reproduce():
    archived()
    results = []
    for name in ("e3-10.json","e3-11.json"):
        original = read(OLD / name)
        q = original["initial"]
        t = Investigation(initial_context(q,None,"empty"),dict(initial=q,sha256=SYNTHETIC,
                                                               row={"status":None}),True)
        error = None
        for request in original["attempts"]:
            try:
                t.request(request["arguments"])
            except ValueError as exc:
                error = str(exc)
                break
        require(t.evidence["row"]==original["retrieved"], "source has changed")
        turn = original["turns"][-1]
        reason = original["events"][-1]["finish"]
        final = finish(t.evidence,turn.get("content"),error or ("no_final" if turn.get("tool_calls") else None))
        results.append(dict(source=name,original_failure=original["failure"],finish=reason,
                            body=turn.get("content"),actions=t.events,evidence=t.evidence,final=final))
    return results


if __name__=="__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    save(OUT/"r2.json",dict(calls=0,examples=reproduce()))
