"""B3 experimental snapshots and single-observation extraction. No transport or scoring."""
from copy import deepcopy
from dataclasses import dataclass
from hashlib import sha256
import json

from context_diff import exclusion
from semantic_proposal import check_definition, check_span, decode, nonempty, require


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def digest(value):
    return sha256(canonical(value).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Frozen:
    version: str
    sha256: str
    content: str

    def payload(self):
        data = json.loads(self.content)
        require(data["version"] == self.version and digest(data) == self.sha256, "snapshot mismatch")
        return data


def freeze(reviewed):
    """Snapshot a reviewed or fixture definition set, never a raw proposal."""
    require(set(reviewed) == {"version", "definitions"} and nonempty(reviewed["version"]),
            "version required")
    definitions = reviewed["definitions"]
    require(isinstance(definitions, list) and definitions, "missing definitions")
    ids = set()
    for d in definitions:
        check_definition(d, {"vocabulary"})
        require(d["temporary_id"] not in ids, "duplicate definition")
        ids.add(d["temporary_id"])
        vocab = d["vocabulary"]
        require(isinstance(vocab, list) and all(map(nonempty, vocab)) and len(set(vocab)) == len(vocab),
                "invalid vocabulary")
    return Frozen(reviewed["version"], digest(reviewed), canonical(reviewed))


def _reference(item, links):
    fields = ("obs", "ref", "document", "revision", "sheet", "measurement", "source_cell", "link")
    matches = [r for r in links if r.get("obs") == item["obs"] or r.get("ref") == item["ref"]]
    require(len(matches) == 1, "ambiguous or missing reference")
    link = matches[0]
    require(all(nonempty(link.get(k)) and (k not in item or link[k] == item[k]) for k in fields)
            and link["link"] == "explicit_note" and link["source_cell"] != link["measurement"],
            "unverified source")
    return {k: link[k] for k in fields}


def validate_transfer(frozen, item, response):
    response = decode(response)
    require(set(response) == {"version", "rows"} and response["version"] == frozen.version,
            "definition version mismatch")
    definitions = frozen.payload()["definitions"]
    rows = response["rows"]
    require(isinstance(rows, list) and len(rows) == len(definitions), "attribute count")
    checked = {}
    for row in rows:
        fields = {"obs", "attribute", "status", "value", "ref", "span"}
        require(isinstance(row, dict) and set(row) in (fields, fields | {"reason"}), "row fields")
        key = row["attribute"]
        require(nonempty(key) and key not in checked and row["obs"] == item["obs"], "row identity")
        if row["status"] == "unknown":
            require(nonempty(row.get("reason")) and all(row[k] is None for k in ("value", "ref", "span")),
                    "invalid abstention")
        else:
            require(row["ref"] == item["ref"], "wrong source")
            check_span(item["text"], row["span"])
            require(row["span"][2] == row["value"], "not a direct quote")
        checked[key] = deepcopy(row)
    result = []
    for d in definitions:
        key = d["temporary_id"]
        require(key in checked, "missing attribute")
        row = checked[key]
        if row["status"] != "unknown":
            state = "known" if row["value"] in d["vocabulary"] else "novel"
            require(row["status"] == state, "vocabulary mismatch")
        result.append(row)
    return result


def extract(frozen, item, links, provider):
    link = _reference(item, links)
    require(not exclusion(item.get("text")), "unsafe note")
    masked = dict(obs="p", ref="f", text=item["text"])
    response = provider(dict(frozen.payload(), item=masked.copy()))
    rows = validate_transfer(frozen, masked, response)
    for row in rows:
        row["obs"] = item["obs"]
        if row["status"] != "unknown":
            row.update(ref=item["ref"], source=dict(link, quote=item["text"]))
    return rows


def run_transfer(frozen, items, links, provider_for):
    """One attempt per observation. Never synthesize abstentions for failed requests."""
    rows, errors = [], []
    require(len({i["obs"] for i in items}) == len(items), "duplicate observation")
    for item in items:
        try:
            rows.extend(extract(frozen, item, links, provider_for(item["obs"])))
        except (OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
            errors.append(dict(obs=item["obs"], error=type(error).__name__, reason=str(error)))
    return dict(version=frozen.version, definition_sha256=frozen.sha256, rows=rows, errors=errors)
