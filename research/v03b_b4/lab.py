"""Standalone finite-domain experiment. Synthetic records only, no runtime writes."""
from collections import Counter
from fractions import Fraction
from itertools import product
from pathlib import Path
import json
import hashlib
import sys

ROOT = Path(__file__).resolve().parent


def load(rel):
    return json.loads((ROOT / rel).read_text(encoding="utf-8-sig"))


def digest(value):
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def unique(items):
    mapped = {r["id"]: r for r in items}
    if len(mapped) != len(items):
        raise ValueError("duplicate id")
    return mapped


def prepare(definitions, domain, observations):
    if (domain["definition_sha256"] != digest(definitions) or
            domain["definition_version"] != definitions["version"]):
        raise ValueError("definition mismatch")
    axes = domain["axes"]
    if len(set(axes)) != len(axes) or not 1 <= len(axes) <= 3:
        raise ValueError("axes")
    vocab = {d["temporary_id"]: set(d["vocabulary"]) for d in definitions["definitions"]}
    if any(len(vocab[x]) != 2 for x in axes):
        raise ValueError("not binary")
    states = [tuple(s) for s in domain["states"]]
    if (not states or len(set(states)) != len(states) or
            any(len(s) != len(axes) or any(v not in vocab[x] for x, v in zip(axes,s)) for s in states)):
        raise ValueError("states")
    rows, excluded = {}, {}
    for oid, obs in unique(observations).items():
        if obs["domain_sha256"] != digest(domain):
            raise ValueError("observation scope")
        ref = obs["reference"]
        if not all(ref.get(k) for k in ("document","revision","sheet","measurement","note")) or ref["link"] != "explicit_note":
            raise ValueError("link")
        values = []
        for axis in axes:
            f = obs["features"][axis]
            if f["status"] != "known":
                if f["status"] not in ("unknown","novel","error"):
                    raise ValueError("status")
                excluded.setdefault(oid, []).append([axis,f["status"]])
                continue
            a,b,t = f["span"]
            if not (type(a) is int and type(b) is int and 0 <= a < b <= len(obs["text"])
                    and obs["text"][a:b] == t == f["value"] and t in vocab[axis]):
                raise ValueError("quote")
            values.append(t)
        if oid not in excluded:
            if tuple(values) not in states:
                raise ValueError("state outside reviewed domain")
            rows[oid] = states.index(tuple(values))
    return rows, excluded


def rank(tables, rows, probes):
    ranked = []
    for name, probe in unique(probes).items():
        ids, cost = probe["obs"], probe["cost"]
        if not ids or len(ids) != len(set(ids)) or type(cost) is not int or cost <= 0:
            raise ValueError("probe")
        if any(i not in rows for i in ids):
            continue
        groups = Counter("".join(t[rows[i]] for i in ids) for t in tables)
        cut = (len(tables)**2 - sum(n*n for n in groups.values()))//2
        if cut:
            ranked.append(dict(id=name, obs=ids, cost=cost, separated=cut,
                               worst=max(groups.values()), groups=dict(groups)))
    return sorted(ranked, key=lambda p:(-Fraction(p["separated"],p["cost"]),p["worst"],p["id"]))


def cover(tables,rows,ranked):
    """All Boolean completions, deterministic complete answers, additive fixed costs."""
    free = frozenset(i for i,col in enumerate(zip(*tables)) if len(set(col))>1)
    best = {frozenset(): (0,0,())}
    for p in sorted(ranked,key=lambda p:p["id"]):
        ids = frozenset(rows[x] for x in p["obs"]) & free
        for known,(cost,decisions,path) in list(best.items()):
            union = known | ids
            candidate = cost+p["cost"],decisions+len(p["obs"]),path+(p["id"],)
            if union not in best or candidate < best[union]:
                best[union] = candidate
    if free not in best:
        return None
    cost,n,plan = best[free]
    return dict(cost=cost,individual_decisions=n,probes=list(plan))


def compare(definitions, domain, observations, labels, probes):
    rows, excluded = prepare(definitions, domain, observations)
    by_id = unique(observations)
    out = dict(tables=[], first=None, ranked=[], excluded=excluded, conflicts=[], ignored=[])
    labels_seen, by_obs, by_state = {}, {}, {}
    for c in labels:
        oid, y = c["obs"], c["eligibility"]
        if c["id"] in labels_seen and labels_seen[c["id"]] != c:
            raise ValueError("changed record")
        labels_seen[c["id"]] = c
        if (c["domain_sha256"] != digest(domain) or c["observation_sha256"] != digest(by_id[oid])
                or not all(c.get(k) for k in ("reviewer","evidence","quote"))):
            raise ValueError("confirmation mismatch")
        if y not in ("allowed","forbidden","unknown"):
            raise ValueError("label")
        if y == "unknown" or oid not in rows:
            out["ignored"].append(c["id"])
            continue
        v = "1" if y == "allowed" else "0"
        by_obs.setdefault(oid,set()).add(v)
        by_state.setdefault(rows[oid],set()).add(v)
    conflicts = sorted(k for k,v in by_obs.items() if len(v)>1)
    if conflicts:
        return dict(out,action="evidence_conflict",conflicts=conflicts)
    conflicts = sorted(k for k,v in by_state.items() if len(v)>1)
    if conflicts:
        return dict(out,action="missing_dimension_or_conflict",conflicts=conflicts)
    if set().union(*by_state.values()) != {"0","1"}:
        return dict(out,action="no_confirmed_contrast")
    tables = ["".join(t) for t in product("01",repeat=len(domain["states"]))
              if all(t[i] in ys for i,ys in by_state.items())]
    ranked = rank(tables, rows, probes)
    action = ("candidate_only" if len(tables)==1 else
              "inspect_disagreement" if ranked else "seek_new_source")
    return dict(out,tables=tables,ranked=ranked,full_plan=cover(tables,rows,ranked),first=ranked[0]["id"] if ranked else None,action=action)


def run():
    definitions = load("inputs/definitions.json")
    domain = load("inputs/domain.json")
    obs = load("inputs/observations.json")
    initial = load("inputs/initial.json")
    options = unique(load("inputs/probes.json"))
    results = []
    for sc in load("experiments/scenarios.json"):
        probes = [dict(options[k],cost=sc["costs"].get(k,options[k]["cost"])) for k in sc["available"]]
        result = compare(definitions,domain,obs,initial+sc["extra"],probes)
        results.append(dict(case=sc["case"],**result))
    return results


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("python lab.py output.json")
    with Path(sys.argv[1]).open("x",encoding="utf-8") as stream:
        json.dump(run(),stream,ensure_ascii=False,indent=2)
