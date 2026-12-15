"""3F.2 finite alternatives, append-only review histories and read-only classifications."""
from collections import defaultdict
from copy import deepcopy
from itertools import product

from semantic_proposal import check_span, nonempty, require
from semantic_transfer import canonical, digest

SCOPE = {"parent","rule","purpose","form","target"}
ANSWERS = {"include":True,"exclude":False}
PENDING = {"unknown":"stop_repeat","conditional":"investigate_condition"}
NON_TARGET = {"other_target","other_event","negated","missing"}
RESERVED = {"partial","unmodeled","base","none"}


def valid_scope(scope):
    return isinstance(scope,dict) and SCOPE<=scope.keys() and all(map(nonempty,scope.values()))


def alternatives(model,scope):
    """Compile all predictions without reviewing any answers."""
    axes, questions = model["axes"],model["questions"]
    require(axes and questions and valid_scope(scope) and valid_scope(model["scope"])
            and scope.keys()==model["scope"].keys(),"incomplete scope")
    owners, old = {},{}
    for axis,item in axes.items():
        profiles, words = item["profiles"],item["old"]
        require(nonempty(axis) and profiles and isinstance(words,list) and words
                and all(map(nonempty,words)) and len(words)==len(set(words)),"invalid axis")
        old[axis] = sorted(words)
        probes = set(next(iter(profiles.values())))
        require(probes and all(map(nonempty,probes)) and not probes.intersection(RESERVED|owners.keys()),
                "ambiguous probe")
        for name,values in profiles.items():
            require(nonempty(name) and values.keys()==probes and all(type(v) is bool for v in values.values()),
                    "incomplete profile")
        owners.update({p:axis for p in probes})
    for q,item in questions.items():
        require(nonempty(q) and nonempty(item.get("text")) and item["probe"] in owners,"invalid question")
    require({q["probe"] for q in questions.values()}==owners.keys(),"missing question")
    # Label order follows the first question for each axis, independent of JSON object order.
    order = list(dict.fromkeys(owners[questions[q]["probe"]] for q in sorted(questions)))
    pool = {}
    for names in product(*(sorted(axes[a]["profiles"]) for a in order)):
        label = "".join(names)
        require(label not in pool,"ambiguous display label")
        rules = {axis:axes[axis]["profiles"][name] for axis,name in zip(order,names)}
        predictions = {q:rules[owners[d["probe"]]][d["probe"]] for q,d in questions.items()}
        content = dict(scope=scope,observed=old,profiles=rules,questions=questions)
        pool[label] = dict(id=digest(content),profiles=rules,predictions=predictions)
    require(len({h["id"] for h in pool.values()})==len(pool),"duplicate hypothesis")
    return pool


def fact_index(model, facts):
    index = {}
    for f in facts:
        require(all(nonempty(f.get(k)) for k in ("id","axis","ref","revision","text","relation","probe"))
                and f["id"] not in index and f["axis"] in model["axes"],"invalid source or fact ID")
        relation, spans = f["relation"],f["spans"]
        require(relation in NON_TARGET|{"direct","conflict"} and isinstance(spans,list)
                and (relation=="missing" or spans),"missing source evidence")
        for s in spans:
            check_span(f["text"],s)
        require(len(set(map(tuple,spans)))==len(spans),"duplicate citation")
        if relation=="direct" and f["probe"]=="base":
            require(all(s[2] in model["axes"][f["axis"]]["old"] for s in spans),"unverified base term")
        index[f["id"]] = f
    return dict(sorted(index.items()))


def classify(fact, survivors):
    relation,probe = fact["relation"],fact["probe"]
    if not survivors:
        return "blocked","branch_blocked"
    if relation=="conflict":
        return "source_conflict",relation
    if relation in NON_TARGET:
        return "unknown",relation
    if probe=="base":
        return "known","observed"
    votes = {h["profiles"][fact["axis"]].get(probe) for h in survivors}
    if votes=={True}:
        return "novel_candidate","unanimous_include"
    if votes=={False}:
        return "out_of_scope","unanimous_exclude"
    return "boundary_pending",("unmodeled_or_incomplete" if None in votes else "disagreement")


def reviews(events,scope,questions):
    """Replay a prefix independently. A retraction masks one verified review ID only."""
    seen,active,pending,excluded,errors = {},{},{},{},[]
    retractions,duplicates = {},[]
    for i,e in enumerate(events):
        key = e.get("id") if isinstance(e,dict) else None
        try:
            require(nonempty(key),"missing ID")
            if key in seen:
                require(canonical(e)==canonical(seen[key]),"ID collision")
                duplicates.append(dict(step=i+1,id=key))
                continue
            seen[key] = e
            require(valid_scope(e.get("scope")) and e["scope"].keys()==scope.keys(),"bad scope")
            if e.get("kind")=="retract":
                target=e.get("target")
                require(nonempty(target) and e["scope"]==scope and target in active,"invalid retraction")
                del active[target]
                retractions[key]=target
                continue
            require(e.get("kind")=="review" and all(nonempty(e.get(k)) for k in
                    ("q","answer","reviewer","ref","quote")),"invalid review")
            require(e["q"] in questions and e["answer"] in ANSWERS.keys()|PENDING.keys(),"bad question or answer")
            mismatch = sorted(k for k in scope if e["scope"][k]!=scope[k])
            if mismatch:
                excluded[key] = mismatch
            elif e["answer"] in PENDING:
                pending[key] = e
            else:
                active[key] = e
        except ValueError as exc:
            errors.append(dict(step=i+1,id=key,reason=str(exc)))
    return active,pending,dict(excluded=excluded,invalid=errors,retractions=retractions,duplicates=duplicates)


def snapshot(pool,questions,facts,scope,events):
    active,pending,log = reviews(events,scope,questions)
    by_question=defaultdict(set)
    for e in active.values():
        by_question[e["q"]].add(e["answer"])
    conflicts = {q:sorted(k for k,e in active.items() if e["q"]==q)
                 for q,answers in by_question.items() if len(answers)>1}
    reasons = {label:sorted(k for k,e in active.items() if h["predictions"][e["q"]]!=ANSWERS[e["answer"]])
               for label,h in pool.items()}
    survivors = {label:h for label,h in pool.items() if not reasons[label]}
    if log["invalid"]:
        status = "invalid_evidence"
        survivors = {}
    elif conflicts:
        status = "evidence_conflict"
    elif not survivors:
        status = "hypothesis_gap"
    else:
        status = "candidate_only" if len(survivors)==1 else "investigating"

    scores,actions = {},{}
    for q in sorted(questions):
        yes = sum(h["predictions"][q] for h in survivors.values())
        scores[q] = yes*(len(survivors)-yes)
        unresolved = [e for e in pending.values() if e["q"]==q]
        held = {e["answer"] for e in unresolved}
        distinct = {(e["reviewer"],e["answer"],e["quote"]) for e in unresolved}
        if not survivors:
            actions[q] = "blocked"
        elif not scores[q]:
            actions[q] = "no_split"
        elif len(distinct)<len(unresolved):
            actions[q] = "stop_repeat"
        elif held:
            actions[q] = PENDING["conditional" if "conditional" in held else "unknown"]
        else:
            actions[q] = "search_sources"
    first = min((q for q in scores if scores[q]),key=lambda q:(-scores[q],q),default=None)
    classifications = {k:classify(f,survivors.values()) for k,f in facts.items()}
    return dict(status=status,remaining=sorted(survivors),active=sorted(active),
                pending={k:dict(q=e["q"],answer=e["answer"],avoid=e["reviewer"]) for k,e in pending.items()},
                conflicts=conflicts,rejected={k:v for k,v in reasons.items() if v},
                next_question=first,separated=scores,actions=actions,
                states={k:v[0] for k,v in classifications.items()},
                state_reasons={k:v[1] for k,v in classifications.items()},**log)


def analyze(model, facts, branch):
    """An immutable result at each prefix, including the initial empty review set."""
    require(nonempty(branch.get("id")) and isinstance(branch.get("events"),list),"bad scenario")
    scope = branch["scope"]
    pool = alternatives(model,scope)
    indexed = fact_index(model,facts)
    context = dict(branch=branch["id"],scope=scope,model=model,facts=indexed,pool=pool)
    root = digest(context)
    previous,history = None,[]
    for step in range(len(branch["events"])+1):
        events = branch["events"][:step]
        now = snapshot(pool,model["questions"],indexed,scope,events)
        item = dict(step=step,previous=previous,event=events[-1] if events else None,**now)
        previous = digest([root,item])
        history.append(dict(item,snapshot_id=previous))
    return deepcopy(dict(**context,context_sha256=root,history=history,head=previous,
                         permissions=dict(approve=False,publish=False,select=False,decide=False,send=False)))


def current(packet, model, facts, branch):
    """Reproducibility against the supplied current sources grants no permissions."""
    return canonical(packet)==canonical(analyze(model,facts,branch))


def project(packet):
    last=packet["history"][-1]
    return deepcopy({k:last[k] for k in ("status","remaining","next_question","states")})
