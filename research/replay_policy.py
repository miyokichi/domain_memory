"""3E.2 pure offline decisions. No changes to the public schema or existing validators."""
from review_response import normalize
from semantic_proposal import nonempty, require
from semantic_transfer import canonical, digest


def remap(raw, frozen, field):
    """One batch, either the D2 root or the E3 features object. Never infer aliases."""
    require(field in ("","features"), "unsupported attribute path")
    obj, envelope = normalize(raw)
    attrs = obj.get(field) if field else obj
    require(isinstance(attrs,dict), "missing attribute map")
    batch = frozen.payload()["definitions"]
    ids = {d["temporary_id"] for d in batch}
    require(len(ids)==len(batch) and all(map(nonempty,ids)), "invalid definition IDs")
    if attrs.keys()==ids:
        mode = "canonical"
        mapping = {k:k for k in attrs}
    else:
        mapping = {d["proposed_name"]:d["temporary_id"] for d in batch}
        require(len(mapping)==len(batch) and all(map(nonempty,mapping)) and not ids.intersection(mapping),
                "ambiguous frozen names")
        require(attrs.keys()==mapping.keys(), "expected complete exact names or complete IDs")
        mode = "exact_name"
    converted = {mapping[k]:v for k,v in attrs.items()}
    result = dict(obj,features=converted) if field else converted
    return result, dict(mode=mode,definition_sha256=frozen.sha256,version=frozen.version,
                        path="$.features" if field else "$",mapping=mapping,original_keys=list(attrs),
                        envelope=envelope,before=digest(obj),after=digest(result))


def revision(before, current, expected_snapshot):
    """Decide the next operation for trusted receipts. Never issue an acceptance."""
    def decision(action, reason):
        return dict(action=action,reason=reason,before=digest(before),current=digest(current),
                    expected_snapshot=expected_snapshot)

    if not isinstance(current,dict) or current.get("link")=="io_error":
        return decision("error","current lookup failed")
    if not isinstance(before,dict) or before.get("link")!="linked":
        return decision("blocked","no original link")
    if not nonempty(expected_snapshot) or current.get("snapshot")!=expected_snapshot:
        return decision("blocked","unverified current snapshot")
    for field in ("obs","target","scope","definition_sha256"):
        if not nonempty(before.get(field)) or before[field]!=current.get(field):
            return decision("blocked",field)
    if current.get("link") in ("not_found","conflict","missing_key","revision_mismatch"):
        return decision("hold",current["link"])
    if current.get("link")!="linked":
        return decision("error","unverified link")
    for receipt in (before,current):
        if not all(nonempty(receipt.get(k)) for k in ("snapshot","note","text")):
            return decision("blocked","incomplete source")
        key = receipt.get("key")
        if not isinstance(key,list) or len(key)!=3 or not all(map(nonempty,key)):
            return decision("blocked","incomplete key")
        if "dependencies" in receipt and not (isinstance(receipt["dependencies"],dict)
                                               and receipt["dependencies"] and
                                               all(map(nonempty,receipt["dependencies"].values()))):
            return decision("blocked","missing dependency")
    # Even an unchanged substring is unsafe when the surrounding text has changed.
    for k in sorted((before.keys() | current.keys())-{"snapshot"}):
        if k not in before or k not in current or canonical(before[k])!=canonical(current[k]):
            return decision("reextract",k)
    return decision("revalidate","unchanged context")


def question_actions(items):
    """Reduce reviewed needs within one session only. Keep independent overlap flags."""
    seen, rows = set(), []
    for q in items:
        need = tuple(q[k] for k in ("observation","gap","decision","owner"))
        if q["changes"] is None:
            category = "uncertain"
        elif q["known"]:
            category = "known"
        elif q["outside"]:
            category = "outside"
        elif q["changes"] is not True:
            category = "uncertain"
        elif need in seen:
            category = "duplicate"
        else:
            seen.add(need)
            category = "needed"
        rows.append(dict(q,category=category,suppress=category in ("known","outside","duplicate")))
    return rows
