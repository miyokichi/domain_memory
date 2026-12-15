"""Investigation proposals for all Boolean completions of a reviewed domain."""
from collections import Counter
from fractions import Fraction

from semantic_proposal import nonempty, require


def validate_probes(probes):
    seen = set()
    for p in probes:
        key, ids, cost = p.get("id"), p.get("obs"), p.get("cost")
        require(nonempty(key) and key not in seen, "missing or repeated probe ID")
        require(isinstance(ids, list) and ids and all(map(nonempty, ids))
                and len(set(ids)) == len(ids), "invalid probe targets")
        require(type(cost) is int and cost > 0, "cost must be a positive integer")
        seen.add(key)


def _minimum_cost(free, probes, positions):
    # A bit per free state. Each probe can be purchased once. Keep the cheapest
    # way to reach each mask, then prefer fewer judgments and stable probe IDs.
    goal = sum(1 << i for i in free)
    plans = {0: (0, 0, ())}
    for p in sorted(probes, key=lambda p: p["id"]):
        covers = goal & sum(1 << i for i in {positions[o] for o in p["obs"]})
        for mask, (cost, n, keys) in list(plans.items()):
            combined = mask | covers
            option = (cost + p["cost"], n + len(p["obs"]), keys + (p["id"],))
            if combined not in plans or option < plans[combined]:
                plans[combined] = option
    if goal in plans:
        cost, n, keys = plans[goal]
        return dict(cost=cost, individual_decisions=n, probes=list(keys))
    return None


def plan(domain, positions, tables, probes, pending):
    scope = domain["scope"]
    states = domain["states"]
    free = {i for i in range(len(states)) if len({t[i] for t in tables}) > 1}
    ranked, repeats, excluded = [], [], {}
    covered = set()
    for p in sorted(probes, key=lambda p: p["id"]):
        ids = p["obs"]
        if not all(o in positions for o in ids):
            excluded[p["id"]] = "unverified_observation"
            continue
        avoid = sorted({person for o in ids for person in pending.get(o, ())})
        if p.get("reviewer") in avoid:
            excluded[p["id"]] = "seek_different_source"
            continue
        indices = [positions[o] for o in ids]
        groups = Counter("".join(t[i] for i in indices) for t in tables)
        separated = (len(tables)**2 - sum(size**2 for size in groups.values())) // 2
        if not separated:
            repeats.append(p["id"])
            continue
        covered.update(indices)
        targets = "、".join(f'{o}（{" / ".join(states[i])}）' for o, i in zip(ids, indices))
        each = "それぞれ" if len(ids) > 1 else ""
        question = (f'規定{scope["rule"]} 第{scope["revision"]}版の「{scope["purpose"]}」について、'
                    f'同じ適用範囲で{targets}は{each}使用できますか。'
                    '可・不可・条件付き・不明から選び、条件と根拠箇所を添えてください。')
        ranked.append(dict(id=p["id"], obs=ids, cost=p["cost"], separated=separated,
                           efficiency=str(Fraction(separated, p["cost"])), worst=max(groups.values()),
                           groups=dict(groups), avoid_reviewers=avoid, question=question,
                           individual_decisions=len(ids)))
    ranked.sort(key=lambda p: (-Fraction(p["efficiency"]), p["worst"], p["id"]))
    uncovered = sorted(free - covered)
    steps = [f'規定{scope["rule"]} 第{scope["revision"]}版で当該用途の明文を探す',
             '同一適用範囲の独立した確認記録を照合する']
    for i in sorted(free):
        steps.append("「" + " / ".join(states[i]) + "」に対応する原資料と引用元を探す")
    if uncovered:
        steps.append("提示された確認先では全状態を識別できないため、未収録条件の資料を追加する")
    if ranked:
        steps.append("資料で解決できなければ未回答者を避けて確認する")
    if not free:
        steps.append("予測を固定し、同じ適用範囲の別ロットで再現性と反例を確認する")
    return dict(first=ranked[0]["id"] if ranked else None, ranked=ranked, repeat_probes=repeats,
                excluded_probes=excluded, total_pairs=len(tables)*(len(tables)-1)//2,
                uncovered_states=uncovered, full_plan=_minimum_cost(free, ranked, positions),
                investigation=steps)
