"""Live single-quote B3 extraction. No grader or response fixture inputs."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from live import HERE, MODEL, ask, save, checksum
from source_meaning import definitions, extract_rows, literal, VERSION, PROMPT
from source_reader import inspect_book, SYNTHETIC, workbook
from semantic_transfer import digest, canonical
from semantic_proposal import require

FROZEN = "430f18e780afbef91f816c1e9b60caf20a45b25432c529c4d225cb904291cb13"


def inputs():
    frozen = definitions()
    require(frozen.sha256 == FROZEN, "wrong synthetic definitions")
    rows = [e["row"] for e in inspect_book()]
    require(len(rows) == 12 and sum(r["status"] == "linked" for r in rows) == 8, "unexpected rows")
    return frozen, rows


def run():
    frozen, rows = inputs()
    quotes = {r["quote"] for r in rows if r["status"] == "linked"}
    for i in range(4):
        name = f"e2-{i}" if i else "literal"
        if (HERE / (name + ".json")).exists():
            raise FileExistsError(name)
        events = []

        def live(p):
            require(p["text"] in quotes and p == dict(frozen.payload(), text=p["text"]), "unexpected input")
            r = ask([dict(role="system", content=PROMPT),
                     dict(role="user", content=json_text(p))], events, response_format={"type":"json_object"})
            require(not r.get("tool_calls"), "unexpected tool")
            return r["content"]

        predictions, log = extract_rows(rows, frozen, live if i else literal, timed=bool(i))
        save(name + ".json", dict(rows=predictions, mode="local_llm" if i else "literal", sha256=SYNTHETIC))
        save(name + ".log.json", dict(events=events, responses=log, model=MODEL if i else None,
             trial=name, retries=0, temperature=0 if i else None, prompt_version=VERSION,
             prompt_hash=digest(PROMPT), definition=frozen.version, definition_sha256=FROZEN,
             workbook_sha256=SYNTHETIC, prediction_sha256=checksum(HERE / (name + ".json"))))
        print(name, len(events), sum("error" in r for r in log), flush=True)
        require(not any(e.get("served_model", MODEL) != MODEL for e in events), "model mismatch")
        if i and all("error" in e for e in events):
            break
    workbook()


def json_text(p):
    import json
    return json.dumps(p, ensure_ascii=False)


if __name__ == "__main__":
    run()
