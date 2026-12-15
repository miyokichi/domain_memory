"""C2. Pure observation-level shadow evaluation. No scoring or file access."""
from semantic_proposal import check_span, nonempty, require
from semantic_transfer import digest, freeze, validate_transfer
from eligibility import compare

LOCATION = ("document", "revision", "sheet", "cell")
SCOPE = ("product", "process", "line", "item", "purpose", "rule", "revision", "family",
         "form_revision", "aggregation_population", "aggregation_window")


def project(q):
    """Allow only Q0 fields, including in nested objects."""
    result = {k: q[k] for k in ("id", "lot", "header", "unit") if nonempty(q.get(k))}
    if type(q.get("value")) in (int, float):
        result["value"] = q["value"]
    for key, fields in (("reference", LOCATION), ("scope", SCOPE)):
        obj = q.get(key)
        result[key] = {k: obj[k] for k in fields if nonempty(obj.get(k))} if isinstance(obj, dict) else {}
    return result


def _synthetic_features(table, q, evidence):
    # The supplied review concerns meaning only. It is never a B4 eligibility label.
    features = evidence.get("features")
    axes = table["domain"]["axes"]
    if not isinstance(features, dict) or set(features) != set(axes):
        return "missing_attribute", None
    text = evidence.get("text")
    if not nonempty(text):
        return "bad_quote", None
    ref = digest(evidence["note"])
    item = dict(obs=q["id"], ref=ref, text=text)
    frozen = freeze(table["definitions"])
    vocab = {d["temporary_id"]: d["vocabulary"] for d in frozen.payload()["definitions"]}
    rows = []
    for axis in axes:
        feature = features[axis]
        if not isinstance(feature, dict) or set(feature) != {"span", "status", "value"}:
            return "missing_attribute", None
        row = dict(feature, obs=q["id"], attribute=axis)
        if row["status"] == "unknown":
            if row["value"] is not None or row["span"] is not None:
                return "unverified", None
            row.update(ref=None, reason="missing_attribute")
        else:
            try:
                check_span(text, row["span"])
            except ValueError:
                return "bad_quote", None
            if row["span"][2] != row["value"]:
                return "bad_quote", None
            status = "known" if row["value"] in vocab[axis] else "novel"
            if row["status"] != status:
                return "unverified", None
            row["ref"] = ref
        rows.append(row)
    verified = validate_transfer(frozen, item, dict(version=frozen.version, rows=rows))
    if "novel" in [r["status"] for r in verified]:
        return "novel", None
    if any(r["status"] != "known" for r in verified):
        return "missing_attribute", None
    return None, verified


def predict(table, q, delta=None):
    """Return the compact result and the matching B4 row index (zero based)."""
    source = q["reference"]
    base = dict(id=q["id"], source=source, state=None, note=None)

    def hold(reason):
        return dict(base, result="unknown", reason=reason), None

    domain = table["domain"]
    scope = q["scope"]
    if any(nonempty(scope.get(k)) and scope[k] != v for k, v in domain["scope"].items()):
        return dict(base, result="out_of_scope", reason="scope"), None
    if scope != domain["scope"] or q.get("unit") != table["unit"]:
        return hold("unverified")
    if delta is None:
        return hold("no_context")
    if (not isinstance(delta, dict) or set(delta) != {"parent_sha256", "evidence"}
            or delta["parent_sha256"] != digest(q)):
        return hold("link_mismatch")
    e = delta["evidence"]
    if not isinstance(e, dict) or not isinstance(e.get("note"), dict):
        return hold("no_context")
    note = e["note"]
    if (not all(nonempty(source.get(k)) and nonempty(note.get(k)) for k in LOCATION)
            or note.get("target") != source or note["cell"] == source["cell"]
            or any(note[k] != source[k] for k in ("sheet", "document"))):
        return hold("link_mismatch")
    if note["revision"] != source["revision"] or source["revision"] != scope["form_revision"]:
        return hold("revision_mismatch")
    if (set(e) - {"review", "definition_sha256", "note", "features", "text"}
            or e.get("review") != "synthetic_verified"
            or e.get("definition_sha256") != domain["definition_sha256"]):
        return hold("unverified")
    reason, verified = _synthetic_features(table, q, e)
    if reason:
        return hold(reason)
    pin = digest([table["axes"], table["unit"], note, e["text"]])
    if pin != table["note_pins"].get(source["document"]):
        return hold("link_mismatch")

    reference = {k: source[k] for k in ("document", "revision", "sheet")}
    reference.update(link="explicit_note", measurement=source["cell"], note=note["cell"])
    obs = dict(id=q["id"], reference=reference, text=e["text"], domain_sha256=digest(domain),
               features={r["attribute"]: r for r in verified})
    checked = compare(table["definitions"], domain, [obs], [], [])
    index = checked["positions"][q["id"]]
    match = table["mapping"][index]
    require(match["state"] == domain["states"][index] and type(match["eligible"]) is bool,
            "invalid mapping")
    return dict(base, result="allowed" if match["eligible"] else "forbidden",
                state=match["state"], reason=None, note=note), index
