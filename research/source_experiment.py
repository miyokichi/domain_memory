"""Prediction worker executed inside a project-local temporary directory."""
from hashlib import sha256
import http.client
import json
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from demo_source import agent_trials
from replay_handoff import read
from semantic_proposal import require
from semantic_transfer import digest
from demo_semantics import local_chat
from source_meaning import VERSION, PROMPT, definitions, literal, fixed, extract_rows, replay
from source_reader import ROOT, SYNTHETIC, inspect_book, initial_inputs, workbook


def save(path, value):
    with path.open("x", encoding="utf8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
        stream.write("\n")


def check_loaded(model, port):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request("GET", "/v1/models")
        res = conn.getresponse()
        require(res.status == 200 and model in [m["id"] for m in json.loads(res.read())["data"]],
                "not listed by local server")
    finally:
        conn.close()


def agent_metrics(runs, direct):
    tests = [r for r in runs if not r["control"]]
    controls = [r for r in runs if r["control"]]
    require(len(tests) == len(direct) and len(controls) == 2, "missing agent trial")
    return dict(trials=len(tests), controls=len(controls), calls=sum(r["calls"] for r in runs),
                reads=sum(r["reads"] for r in tests), steps=sum(r["steps"] for r in runs),
                unnecessary=sum(r["calls"] for r in controls),
                tool_errors=sum(t["role"] == "tool" and not t["succeeded"]
                                for r in runs for t in r["trace"]),
                repeats=sum(r["repeats"] for r in runs),
                retrieved=sum(r["row"] == d for r, d in zip(tests, direct)),
                cited=sum(r["citation_ok"] for r in tests),
                proposals=sum(len(r["questions"] or []) for r in runs),
                unknown_questions=sum(r["questions"] is None for r in runs),
                sent=0, failures=sum("failure" in r for r in runs),
                seconds=sum(r.get("seconds", 0) for r in runs) if tests[0]["autonomous"] else None)


def experiment(out, little, model, port):
    before = sha256(workbook()).hexdigest()
    frozen = definitions()
    if model:
        check_loaded(model, port)
    save(out / "run_example.json", dict(
        host="127.0.0.1", port=1234, temperature=0, max_tool_steps=3,
        requirements="ローカルに読込済みで、JSONとツール呼出に対応するモデルのIDを指定する",
        fixed="python demo_source.py --output results/d-fixed",
        replay="python demo_source.py --replay results/v03d/fixed.responses.json --output results/d-replay",
        local="python demo_source.py --model MODEL_ID --port 1234 --output results/d-local",
        score="python report_source.py --output results/d-local"))
    manifest = dict(before=before, definition_sha256=frozen.sha256, definition_version=frozen.version,
                    model=model, temperature=0 if model else None, port=port if model else None,
                    prompt_version=VERSION, agents={}, methods={}, source_count=0,
                    local_status="requested" if model else "not_run_no_loopback_model_selected")
    initial = initial_inputs()
    save(out / "before.json", [dict(q, status="needs_source") for q in initial])
    evidence = inspect_book()
    require([e["initial"] for e in evidence] == initial, "initial identity changed")
    save(out / "evidence.json", evidence)
    direct = [e["row"] for e in evidence]
    manifest["source_count"] = len(direct)
    failures = []

    def predict(mode, rows, provider=None, timed=False):
        responses = []
        if provider:
            rows, responses = extract_rows(rows, frozen, provider, timed)
            save(out / (mode + ".responses.json"), responses)
            failures.extend(dict(mode=mode, id=r["id"], error=r["error"], cause=r["cause"])
                            for r in responses if "error" in r)
        payload = dict(mode=mode, sha256=before, rows=rows)
        save(out / (mode + ".json"), payload)
        manifest["methods"][mode] = dict(predictions_sha256=digest(payload), calls=len(responses),
            failures=sum("error" in r for r in responses),
            seconds=sum(r.get("seconds", 0) for r in responses) if timed else None)
        return rows

    predict("links_only", direct)
    predict("literal", direct, literal)
    fixed_rows = predict("fixed", direct, fixed)
    saved = ROOT / "saved.json"
    responses = read(saved if saved.exists() else out / "fixed.responses.json")
    manifest["replay_sha256"] = digest(responses)
    predict("replay", direct, replay(responses))
    if model:
        def local(prompt):
            return local_chat(model, port, PROMPT, prompt)
        predict("local_llm", direct, local, True)

    for mode in (["agent_scripted", "agent_local"] if model else ["agent_scripted"]):
        real = mode == "agent_local"
        runs = agent_trials(little, model if real else None, port)
        save(out / (mode + ".trace.json"), runs)
        manifest["agents"][mode] = agent_metrics(runs, direct)
        acquired = []
        for run in runs:
            q = run["initial"]
            for t in run["trace"]:
                if t["role"] == "tool" and not t["succeeded"]:
                    failures.append(dict(mode=mode, id=q["id"], error="tool_failure", tool=t["tool"]))
            if "failure" in run:
                failures.append(dict(mode=mode, id=q["id"], error=run["failure"], control=run["control"]))
            if run["control"]:
                continue
            if run["citation_ok"]:
                acquired.append(run["row"])
            else:
                acquired.append(dict(id=q["id"], cell=q["cell"], value=q["value"], lot=None,
                                     revision=None, mark=None, status="error", note=None, quote=None))
        predict(mode, acquired, local if real else fixed, real)

    requirements = []
    for r in fixed_rows:
        missing = ["independent_meaning_review", "rule_scope", "independent_eligibility",
                   "current_handoff"]
        if r["status"] != "linked":
            missing.append(r["status"])
        if not r.get("features") or any(f[0] != "known" for f in r["features"].values()):
            missing.append("known_attributes")
        requirements.append(dict(id=r["id"], missing=missing, ready=False))
    save(out / "requirements.json", requirements)
    save(out / "failures.json", failures)
    manifest["after"] = sha256(workbook()).hexdigest()
    require(manifest["after"] == before == SYNTHETIC, "source changed")
    manifest["files"] = {p.name: digest(read(p)) for p in sorted(out.glob("*.json"))}
    save(out / "manifest.json", manifest)


if __name__ == "__main__":
    experiment(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3] or None, int(sys.argv[4]))
