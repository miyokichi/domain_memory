import sys, json, re, hashlib
from pathlib import Path
from decimal import Decimal
from collections import Counter, defaultdict

M = ("E0", "E1", "E2")
W = ("primary", "alternate")


def check(x):
    if not x:
        raise ValueError("invalid evaluation contract")


def fields(x, names):
    check(type(x) is dict and set(x) == set(names.split()))


def word(x):
    check(type(x) is str and x.strip() and x == x.strip())
    return x


def ids(a):
    check(type(a) is list)
    b = frozenset(map(word, a))
    check(len(b) == len(a))
    return b


def paths(a):
    check(type(a) is list)
    b = set(map(ids, a))
    check(len(b) == len(a) and all(b))
    return b


def num(x):
    check(re.fullmatch(
        r"-?(0|[1-9][0-9]{0,11})(\.[0-9]{1,9})?",
        word(x)
    ))
    return Decimal(x)


def nm(v, u):
    check(u in ("nm", "µm", "μm", "um"))
    return num(v) * (1 if u == "nm" else 1000)


def index(rows, *keys):
    check(type(rows) is list and rows)
    out = {}
    for r in rows:
        k = tuple(word(r[x]) for x in keys)
        check(k not in out)
        out[k] = r
    return out


def grade(p, g, doc, visible):
    fields(g, "id world pick limit rule reason paths")
    valid = paths(g["paths"])
    pick = g["pick"]

    if pick is None:
        word(g["reason"])
        check(
            not valid
            and g["limit"] is None
            and g["rule"] is None
        )
    else:
        c = doc["cells"][word(pick)]
        fields(c, "role value unit note quote")
        check(c["role"] == "measured")

        word(c["note"])
        word(c["quote"])
        word(g["rule"])

        check(g["reason"] is None)

        value = nm(c["value"], c["unit"])
        limit = num(g["limit"])
        margin = value - limit

    usable = {a for a in valid if a <= visible}

    def result(code, detail):
        return dict(
            code=code,
            detail=detail,
            possible=pick is not None,
            supported_possible=bool(usable)
        )

    try:
        fields(
            p,
            "id mode session version sha decision reason answer"
        )

        d = p["decision"]
        a = p["answer"]

        if d in ("ERROR", "UNKNOWN"):
            check(a is None)
            why = word(p["reason"])

            if d == "ERROR":
                return result("F", "runtime")

            if not pick:
                return result(
                    "H",
                    "proper" if why == g["reason"]
                    else "wrong_reason"
                )

            if usable:
                return result("H", "excess")

            return result(
                "H",
                "no_basis" if why == "no_basis"
                else "wrong_reason"
            )

        check(d in ("OK", "NG") and p["reason"] is None)

        fields(
            a,
            "cell value unit limit rule margin note quote paths"
        )

        for k in ("cell", "rule", "note", "quote"):
            word(a[k])

        measured = nm(a["value"], a["unit"])
        low = num(a["limit"])
        delta = num(a["margin"])
        claimed = paths(a["paths"])

        if not pick:
            return result("W", "should_hold")

        right = (
            a["cell"] == pick
            and measured == value
            and low == limit
            and a["rule"] == g["rule"]
            and delta == margin
            and d == ("OK" if margin >= 0 else "NG")
        )

        basis = (
            bool(claimed)
            and claimed <= usable
            and a["cell"] == pick
            and a["rule"] == g["rule"]
            and a["note"] == c["note"]
            and a["quote"] == c["quote"]
            and a["unit"] == c["unit"]
            and num(a["value"]) == num(c["value"])
        )

        return result(
            "C" if right else "W",
            ("supported_" if basis else "unsupported_")
            + ("correct" if right else "wrong")
        )

    except (ValueError, TypeError, KeyError):
        return result("F", "schema")


def score(plan, docs, preds, gold):
    q = index(plan, "id")
    s = index(docs, "doc")
    p = index(preds, "id", "mode")
    g = index(gold, "id", "world")

    check(set(p) == {
        (i, m) for i, in q for m in M
    })

    check(set(g) == {
        (i, w) for i, in q for w in W
    })

    out = []
    groups = defaultdict(Counter)

    for (i,), r in sorted(q.items()):
        fields(r, "id doc split stage runs")

        word(r["split"])
        word(r["stage"])

        doc = s[word(r["doc"]),]
        fields(doc, "doc sha cells")

        check(re.fullmatch(
            "[a-f0-9]{64}", word(doc["sha"])
        ))

        fields(r["runs"], "E0 E1 E2")
        seen = {}

        for m in M:
            b = r["runs"][m]
            fields(b, "session version visible")

            seen[m] = ids(b["visible"])
            x = p[i, m]

            check(
                x["session"] == word(b["session"])
                and x["version"] == word(b["version"])
                and x["sha"] == doc["sha"]
            )

            for w in W:
                v = grade(x, g[i, w], doc, seen[m])
                k = (w, m, r["split"], r["stage"])

                out.append(dict(id=i, group=k, **v))
                groups[k].update([
                    v["code"], v["detail"]
                ])

        check(seen["E0"] <= seen["E1"] == seen["E2"])

    stats = []

    for k, t in sorted(groups.items()):
        c, e, h, f = (t[x] for x in "CWHF")
        n = c + e + h + f

        stats.append(dict(
            group=k,
            counts=dict(t),
            N=n,
            accuracy=c/n,
            coverage=(c+e)/n,
            precision=c/(c+e) if c+e else None,
            completion=(n-f)/n,
            backed=t["supported_correct"]/n
        ))

    return dict(rows=out, stats=stats)


def unique(pairs):
    d = dict(pairs)
    check(len(d) == len(pairs))
    return d


def bad(_):
    raise ValueError("nonfinite")


def read(path, digest):
    raw = Path(path).read_bytes()
    check(hashlib.sha256(raw).hexdigest() == digest)

    return json.loads(
        raw.decode("utf-8"),
        object_pairs_hook=unique,
        parse_constant=bad
    )


if __name__ == "__main__":
    a = sys.argv[1:]
    check(len(a) == 8)

    data = [
        read(a[j], a[j+1])
        for j in range(0, 8, 2)
    ]

    print(json.dumps(
        score(*data),
        sort_keys=True,
        allow_nan=False,
        separators=(",", ":")
    ))
