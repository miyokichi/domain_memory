from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from hashlib import sha256
import runpy

api = runpy.run_path(str(
    Path(__file__).with_name("score_core.py")
))

score, read, check, M, W = (
    api[k] for k in ("score", "read", "check", "M", "W")
)


def test():
    runs = {
        m: dict(
            session=m,
            version="v",
            visible=[] if m == "E0" else ["lab"]
        )
        for m in M
    }

    q = [
        dict(
            id="toy",
            doc="light",
            split="toy",
            stage="s",
            runs=runs
        )
    ]

    cell = dict(
        role="measured",
        value="0.500",
        unit="µm",
        note="A1",
        quote="toy lamp"
    )

    s = [
        dict(
            doc="light",
            sha="a"*64,
            cells={"B1": cell}
        )
    ]

    a = dict(
        cell="B1",
        value="0.500",
        unit="µm",
        limit="500",
        rule="r",
        margin="0",
        note="A1",
        quote="toy lamp",
        paths=[["lab"]]
    )

    p = [
        dict(
            id="toy",
            mode=m,
            session=m,
            version="v",
            sha="a"*64,
            decision="OK",
            reason=None,
            answer=deepcopy(a)
        )
        for m in M
    ]

    g = [
        dict(
            id="toy",
            world=w,
            pick="B1",
            limit="500",
            rule="r",
            reason=None,
            paths=[["lab"]]
        )
        for w in W
    ]

    def run():
        return score(q, s, p, g)

    def reject(fn):
        try:
            fn()
        except ValueError:
            return
        raise AssertionError("accepted")

    def detail():
        return run()["rows"][-1]["detail"]

    check(
        run()["rows"][0]["detail"]
        == "unsupported_correct"
    )

    check(detail() == "supported_correct")

    for key, value, expected in [
        ("cell", "B2", "unsupported_wrong"),
        ("margin", "1", "supported_wrong"),
        ("quote", "wrong", "unsupported_correct"),
        ("paths", [["lost"]], "unsupported_correct"),
        ("value", True, "schema")
    ]:
        p[-1]["answer"] = dict(a, **{key: value})
        check(detail() == expected)

    p[-1].update(
        answer=None,
        decision="UNKNOWN",
        reason="multi"
    )

    check(
        detail() == "excess"
        and run()["stats"][2]["precision"] is None
    )

    for row in g:
        row.update(
            pick=None,
            limit=None,
            rule=None,
            reason="multi",
            paths=[]
        )

    check(
        detail() == "proper"
        and run()["rows"][0]["code"] == "W"
    )

    p[-1].update(
        decision="ERROR",
        reason="timeout"
    )

    check(detail() == "runtime")

    reject(lambda: score(q, s, p[:-1], g))
    reject(lambda: score(q, s, p+p[:1], g))

    p[0]["version"] = "stale"
    reject(run)

    with TemporaryDirectory() as d:
        path = Path(d)/"toy.json"
        raw = b'{"a":1,"a":2}'
        path.write_bytes(raw)

        reject(lambda: read(
            path, sha256(raw).hexdigest()
        ))

        reject(lambda: read(path, "0"*64))

    print("toy OK")


test()
