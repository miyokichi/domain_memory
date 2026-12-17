"""Export only fixed, synthetic exercises and normalized predictions, never a database or transcript."""
import argparse
from pathlib import Path

from offline import WORK, checksum, read, write_once
from local_review import open_domain
from scripts.discovery.common import digest, require

HERE = Path(__file__).resolve().parent
TASKS = "defij"
PHASES = {"initial": "abcdef", "revised": "abcdef", "followup": "a", "strict": "abcdefgh",
          "staged": "bdefgh", "refined": "defij", "guided": "i"}


def save(path, value):
    if path.exists():
        require(read(path) == value, "frozen_content_changed", str(path))
    else:
        write_once(path, value)


def verified(path, name):
    file = path / (name + ".json")
    require(read(path / "seal.json")[name] == checksum(file), "study_changed", name)
    return read(file)


def archive_task(key):
    paper, folder = WORK / "papers" / key, WORK / "forecast" / key
    receipt = read(WORK / "approved" / (key + ".json"))
    dm = open_domain(key, receipt["round"])
    active = dm.inspect()["active"]
    require(digest(active) == receipt["active_sha256"], "model_changed")
    proposal = dm.history(active["id"])["data"]["arguments"]
    exercise = {"material": verified(paper, "material"), "proposal": proposal,
                "checks": receipt["examples"], "active_sha256": receipt["active_sha256"]}
    if proposal["answers"]:
        answer, = proposal["answers"]
        exercise["question"] = dm.history(answer["question"])["data"]
        exercise["answer"] = verified(paper, "answer")
    require(exercise["material"]["manual"] == receipt["sources"][0]["text"], "manual_changed")
    data = verified(folder, "decisions")
    published = {"incoming": verified(paper, "incoming"), "binding": data["binding"],
                 "operator_correction": data["operator_correction"]}
    predictions = {k: verified(folder, k) for k in "abm"}
    predictions["m"]["result"]["predictions"] = data["predictions"]
    save(HERE / "lessons" / (key + ".json"), exercise)
    save(HERE / "tables" / (key + ".json"), published)
    save(HERE / "predictions" / (key + ".json"), predictions)
    return {"paper": checksum(paper / "seal.json"), "forecasts": checksum(folder / "seal.json"),
            "lesson": digest(exercise), "transfer": digest(published), "predictions": digest(predictions)}


def release():
    hashes = {key: archive_task(key) for key in TASKS}
    incomplete = {}
    for key in "abcgh":
        # No incoming sheet or never-disclosed reply is opened for an unresolved lesson.
        paper = WORK / "papers" / key
        state = open_domain(key, "strict").inspect()
        queries = [q["question"] for q in state["questions"]]
        entry = {"material": verified(paper, "material"), "questions": queries}
        if queries and len(state["sources"]) > 1:
            entry["answer"] = state["sources"][1]["text"]
        incomplete[key] = entry
    save(HERE / "lessons" / "unresolved.json", incomplete)
    phases = {}
    for phase, keys in PHASES.items():
        phases[phase] = {}
        for key in keys:
            data = read(WORK / phase / (key + ".json"))
            steps = []
            for step in data["steps"]:
                steps.append({k: step[k] for k in ("action", "status", "error", "calls")})
            phases[phase][key] = {"steps": steps, "questions": data["questions"],
                                  "self_checked": data["candidate"]}
    save(HERE / "formation.json", phases)
    save(HERE / "fixed.json", {"tasks": hashes, "formation": digest(phases), "unresolved": digest(incomplete)})


def repeated():
    from repeat_cases import GROUPS
    folder = WORK / "repeat"
    data = {"b": [verified(folder, f"original_{n:02d}") for n in range(GROUPS)],
            "m": verified(folder, "memory")}
    save(HERE / "predictions" / "repeat.json", data)
    save(HERE / "repeat_sha256.json", digest(data))
    print("repeat", digest(data))


def single():
    data = {}
    for key in TASKS:
        folder = WORK / "single" / key
        data[key] = [verified(folder, f"{n:02}") for n in range(12)]
    save(HERE / "predictions" / "single.json", data)
    save(HERE / "single_sha256.json", digest(data))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeat", action="store_true")
    parser.add_argument("--single", action="store_true")
    args = parser.parse_args()
    if args.repeat:
        repeated()
    elif args.single:
        single()
    else:
        release()
