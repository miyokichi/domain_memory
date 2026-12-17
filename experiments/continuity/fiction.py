"""Cold additions after the six original trials. Independent manual and intake writers."""
import json

from offline import Local, WORK, checksum, write_once

ASSIGNMENTS = {
    "g": "Invent a craft shop. Name a particular product and a unit. Specify how many supplies a worker "
         "must set aside per order depending on the ordered quantity. Pick exact integer constants.",
    "h": "Invent a fictional arts festival. Name actual entry types, possible flags and actual station names. "
         "Give unambiguous rules for which station processes each entry. Cover all combinations."
}


def fields(*keys):
    return {"type": "object", "properties": {k: {"type": "string"} for k in keys},
            "required": list(keys), "additionalProperties": False}


def issue(model, key, seed):
    folder = WORK / "papers" / key
    if (folder / "seal.json").exists():
        return
    material = json.loads(model.generate(
        "Write a concrete handover note for your fictional replacement in Japanese. Include all rules needed "
        "to do this job. Missing or invalid fields always put the whole order on hold. Use JSON. "
        "title is the name of your shop or festival. goal is a single deliverable per order. "
        "manual contains the complete rules in 3 to 6 sentences. Be specific. No code.",
        ASSIGNMENTS[key], seed=seed, temperature=0.65, limit=600, schema=fields("title", "goal", "manual")))
    incoming = json.loads(model.generate(
        "You are a customer sending a batch of 8 fresh work orders to a worker. Write Japanese. "
        "request is one sentence stating what result you want for each order, without disclosing the rules. "
        "table is an actual CSV string with a header row and 8 lines, no answers or formulae. "
        "Use 案件番号 as the first column and T01 to T08 as identifiers. Include one blank required field. "
        "Supply all the raw data the worker needs. No real people or personal data.",
        json.dumps(material, ensure_ascii=False), seed=seed + 1, temperature=0.4, limit=720,
        schema=fields("request", "table")))
    files = dict(material=material, answer="", incoming=incoming)
    for name, value in files.items():
        write_once(folder / (name + ".json"), value)
    write_once(folder / "seal.json", {s: checksum(folder / (s + ".json")) for s in files})
    print("sealed", key, checksum(folder / "seal.json"), model.stats[-2:], flush=True)


if __name__ == "__main__":
    writer = Local()
    for i, k in enumerate(ASSIGNMENTS):
        issue(writer, k, 900 + i*10)
