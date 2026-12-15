"""H1: inspect frozen synthetic records independently of the scenario experiment."""
from demo_discovery import KIT, BASE, ROOT, checksum, locked, read, records
from semantic_proposal import check_span, require
from semantic_transfer import digest

LIVE = BASE/"live01"
REPLAY = ROOT/"results/v03f1/replay01"
ANNOTATIONS = ROOT/"examples/v03f2/notes.json"


def investigate():
    hashes = locked(LIVE/"checksums.json","3ef90b929249f66992f6ddcedd172b2c6d28efc25a4d57890496252c17a9c21a")
    manifest = locked(REPLAY/"manifest.json","af46e1916559f7cfb45d57a20723d3f169b383e425da9ac72d5bd5badf24a10f")
    prior = locked(REPLAY/"C-audit.json",manifest["files"]["C-audit.json"])
    review = read(ANNOTATIONS)
    require(checksum(REPLAY/"boundaries.md")=="6ac4c3de956576b546efaba61990cda83dc4f4dddb14707bda66a40b63c3f209",
            "changed 3F.1 review")
    frozen = locked(LIVE/"frozen.json",hashes["frozen.json"])
    origin = locked(LIVE/"response-01.json",hashes["response-01.json"])
    require(origin["result"]["definitions"]==frozen["definitions"] and
            manifest["frozen_sha256"]==hashes["frozen.json"],"changed discovery")
    discovered = {r["obs"]:r for r in records("discovery")}
    transfer = {r["obs"]:r for r in records("transfer")}
    require(checksum(KIT/"discovery/records.json")==frozen["discovery_sha256"],"changed discovery source")
    revision = checksum(KIT/"transfer/records.json")
    require(revision==manifest["transfer_sha256"],"changed transfer source")
    definitions,notes = [],[]
    derived = {}
    for d in frozen["definitions"]:
        axis = d["temporary_id"]
        boundary = review["boundaries"][axis]
        for v in d["values"]:
            source=discovered[v["obs"]]
            check_span(source["text"],v["span"])
            require(v["ref"]==source["ref"] and v["value"]==v["span"][2],"discovery mismatch")
        require(sorted({v["value"] for v in d["values"]})==d["vocabulary"],"vocabulary mismatch")
        parent = dict(version=frozen["version"],sha256=hashes["frozen.json"],attribute=axis)
        derived[axis] = dict(parent=parent,hypothesis=boundary["alternative"],limits=boundary["limits"])
        definitions.append(dict(d,origin="model_generated",allowed_values=None,
            business_exclusions=[],unconfirmed=boundary["unconfirmed"],purpose=None,rule=None,
            derived_candidate=dict(**derived[axis],id=digest(derived[axis]),confirmed=False)))
    for n in review["notes"]:
        obs,axis = n["obs"],n["axis"]
        source = transfer[obs]
        require(n["ref"]==source["ref"],"source mismatch")
        check_span(source["text"],n["span"])
        original = []
        for t in prior:
            if t["obs"]!=obs:
                continue
            log = locked(LIVE/t["source"],hashes[t["source"]])
            require(log["attempt"]["obs"]==obs and log["attempt"]["arm"]==t["arm"],"wrong trial")
            item = t["raw"][axis]["row"]
            validated = next(r for r in t["rows"] if r["attribute"]==axis)
            if validated["span"] is not None:
                check_span(source["text"],validated["span"])
                require(validated["ref"]==source["ref"] and item["value"]==validated["span"][2],
                        "bad replay quote")
            original.append(dict(arm=t["arm"],row=item,replay_C=validated,
                                 source=t["source"],sha256=hashes[t["source"]]))
        require({r["arm"] for r in original}=={"brief","full"} and len(original)==2,"missing response")
        boundary = review["boundaries"][axis]
        notes.append(dict(original=original,annotation=dict(n,text=source["text"],revision=revision),
                          frozen_scope=boundary["frozen_scope"],alternative=digest(derived[axis]),
                          under_alternative=boundary["under_alternative"]))
    return dict(version=frozen["version"],sha256=hashes["frozen.json"],
                discovery_revision=frozen["discovery_sha256"],discovery_sources=discovered,
                definitions=definitions,notes=notes,annotation_sha256=checksum(ANNOTATIONS),
                annotation_source=review["source"],reviewer=review["reviewer"],kind=review["kind"],
                business_reviews=[],confirmed_business_concepts=0)
