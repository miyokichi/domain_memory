"""Pure 3F.3 candidate, versioned review and shadow prediction logic."""
from hashlib import sha256
import json
import re
from discovery_trial import require, span, text

VOTES = ("include", "exclude", "unsure")


def digest(obj):
    return sha256(json.dumps(obj, ensure_ascii=False, allow_nan=False,
                             sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def admit(snapshot):
    return (snapshot["status"] == "hypothesis_gap" and not snapshot["remaining"]
            and not snapshot["conflicts"])


def proposals(obj):
    rows = obj.get("hypotheses")
    require(set(obj)=={"hypotheses"} and isinstance(rows,list) and len(rows)<=5, "bad envelope")
    ids, valid, invalid = set(), [], []
    for i,row in enumerate(rows):
        key = row.get("id") if isinstance(row,dict) else None
        if text(key):
            require(key not in ids, "duplicate ID")
            ids.add(key)
        if (text(key) and re.fullmatch("[a-zA-Z0-9]+",key)
                and set(row)=={"id","rule","falsifier"} and all(map(text,row.values()))):
            valid.append(row)
        else:
            invalid.append(i)
    return dict(raw=len(rows),rules=valid,invalid=invalid)


def matrix(obj, rules, cards):
    m = obj.get("predictions")
    require(set(obj)=={"predictions"} and isinstance(m,dict)
            and set(m)=={r["id"] for r in rules}, "hypothesis mismatch")
    for row in m.values():
        require(isinstance(row,dict) and set(row)==set(cards), "card mismatch")
        require(all(v in VOTES for v in row.values()), "invalid vote")
    return m


def question(old, probes, pool, asked):
    pairs = {}
    for q in sorted(set(probes)-set(asked)):
        votes = [old[h][q] for h in pool]
        pairs[q] = votes.count("include") * votes.count("exclude")
    ranked = sorted((q for q in pairs if pairs[q]), key=lambda q:(-pairs[q],q))
    return dict(pairs=pairs,ranked=ranked)


def qualify(old, targets, probes):
    start, uncertain, rejected, groups = [], [], {}, {}
    for h in sorted(old):
        wrong = [q for q,a in targets.items() if old[h][q] != a]
        if any(old[h][q]=="unsure" for q in wrong):
            uncertain.append(h)
        if wrong:
            rejected[h] = wrong
        else:
            start.append(h)
            groups.setdefault(tuple(old[h][q] for q in sorted(probes)),[]).append(h)
    unique = [g[0] for g in groups.values()]
    return dict(start=start, uncertain=uncertain, rejected=rejected, distinct=len(groups),
                groups=list(groups.values()), primary=question(old,probes,start,[]),
                collapsed=question(old,probes,unique,[]))


def review_event(state, q, answer, source):
    require(q and q==state["next"] and answer in VOTES[:2] and text(source),"invalid review")
    body = dict(q=q,answer=answer,source=source,previous=state["head"])
    return dict(body,id=digest(body))


def branch(old, probes, start, world, version, events):
    """Recompute against active evidence. Even a withdrawal advances the head."""
    active, history = {}, []
    previous = digest([version,world,old,sorted(probes),sorted(start)])
    for index,event in enumerate([None,*events]):
        if index:
            require(isinstance(event,dict) and event.get("previous")==previous,"stale event")
            if "retract" in event:
                require(set(event)=={"retract","source","previous"} and text(event["source"])
                        and event["retract"] in active,"invalid withdrawal")
                del active[event["retract"]]
            else:
                require(event==review_event(history[-1],event["q"],event["answer"],event["source"]),
                        "review altered")
                active[event["id"]] = event
        rejected, unsupported = {}, {}
        for h in start:
            for key,e in active.items():
                v = old[h][e["q"]]
                if v=="unsure":
                    unsupported.setdefault(h,[]).append(key)
                elif v!=e["answer"]:
                    rejected.setdefault(h,[]).append(key)
        pool = sorted(set(start)-rejected.keys())
        ask = question(old,probes,pool,[e["q"] for e in active.values()])
        stop = ("empty" if not pool else "single" if len(pool)==1 else
                "budget" if sum("q" in e for e in events[:index])>=2 else
                "indistinguishable" if not ask["ranked"] else None)
        state = dict(previous=previous,event=event,active=list(active),remaining=pool,
                     rejected_opposite=rejected,unsure=unsupported,stop=stop,
                     next=None if stop else ask["ranked"][0], **ask)
        previous = digest(state)
        history.append(dict(state,head=previous))
    return dict(history[-1],history=history,world=world,version=version,status="candidate_only")


def restore(saved, old, probes, start, world, version, events):
    current = branch(old,probes,start,world,version,events)
    require(digest(saved)==digest(current),"invalidated snapshot")
    return current


def fact(row, note):
    require(set(row)=={"id","quotes","reason","status"} and row["id"]==note["id"],"fact binding")
    st,vs,reason = row["status"],row["quotes"],row["reason"]
    require(st in ("complete","partial","unknown","conflict","error"),"invalid status")
    require(isinstance(vs,list) and all(map(text,vs)) and len(vs)==len(set(vs))
            and bool(vs)==(st in ("complete","partial")),"invalid quotes")
    require(text(reason) or (reason is None and st=="complete"),"missing reason")
    return row,[span(note["text"],dict(value=v)) for v in vs]


def match_card(row, symbols, cards):
    if row["status"]!="complete":
        return None
    reverse = {v:k for k,v in symbols.items()}
    quotes = row["quotes"]
    if quotes==["未補正"]:
        methods = set()
    elif all(v in reverse for v in quotes):
        methods = {reverse[v] for v in quotes}
    else:
        return None
    return next((k for k,v in cards.items() if set(v)==methods),None)


def decide(votes, pool, key):
    if key is None or not pool:
        return "hold"
    values = {votes[h][key] for h in pool}
    return next(iter(values)) if len(values)==1 and "unsure" not in values else "hold"


def compare(bundle, symbols, cards):
    votes = {h:{**bundle["old"][h],**row} for h,row in bundle["new"].items()}
    plan, facts = bundle["plan"],bundle["facts"]
    keys = {k:match_card(row,symbols,cards) for k,row in facts.items()}
    def evaluate(pool):
        return {k:"error" if facts[k]["status"]=="error" else decide(votes,pool,q)
                for k,q in keys.items()}
    return dict(keys=keys,before=evaluate(plan["start"]),
                after={w:evaluate(b["remaining"]) for w,b in plan["branches"].items()})
