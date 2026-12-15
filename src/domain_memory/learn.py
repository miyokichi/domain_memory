"""Bounded inference, without any model credentials."""
from .memory import require, fields, number, match, header_issue, SCOPE


def learn_header(memory, finding_id, corrected=None, location=None, source=None, revision=None):
    """Propose one scoped mapping from cited cells. Confirmation is a separate operation."""
    f = memory.finding(finding_id)
    require((source is None) == (revision is None), "specify both source and revision")
    if corrected is None:
        links = memory.review_links(finding_id) or {}
        observations = links.get("observations", [])
        require(len(observations) == 1, "provide corrected input for the cited cell and scope")
        corrected = observations[0]
    cells = corrected["cells"]
    if source is not None:
        cells = [c for c in cells if c["source"] == source and c["revision"] == revision]
    if location is None:
        cells = [c for c in cells if any(match(d, c, "source revision location")
                                         for d in f["documents"])]
    else:
        cells = [c for c in cells if c["location"] == location]
    require(len(cells) == 1, "need one cited cell; specify source, revision and location")
    c = cells[0]
    fields(c, "header source revision location unit")
    issue = header_issue(c["header"])
    require(not issue and c.get("role", "measured") == "measured", issue or "not measured")
    require(any(match(d, c, "source revision location") for d in f["documents"]),
            "the finding must cite the corrected cell")
    number(c["value"], c["unit"])
    return dict(kind="binding", role="measured", finding_id=finding_id,
                **{k: corrected[k] for k in (SCOPE + " report layout").split()},
                **{k: c[k] for k in ("source", "revision", "location", "header")})


def contrast(samples, probes, limits=(190, 200, 210), max_loss=30):
    """Filter hypotheses and suggest a maximally separating next example."""
    require(bool(samples), "provide labelled examples")
    tests = {f"measured >= {n}": (lambda d, m, n=number(n): m >= n) for n in limits}
    tests[f"design - measured <= {max_loss}"] = lambda d, m: d - m <= number(max_loss)
    def predict(h, row):
        return "OK" if tests[h](number(row["design"]), number(row["measured"])) else "NG"
    remaining = [h for h in tests if all(predict(h, r) == r["result"] for r in samples)]
    options = []
    for p in probes:
        votes = {h: predict(h, p) for h in remaining}
        count = list(votes.values()).count("OK")
        if 0 < count < len(votes):
            options.append((min(count, len(votes)-count), dict(case=p, predictions=votes)))
    return dict(hypotheses=remaining, next=max(options, key=lambda t:t[0])[1] if options else None,
                status="conflict" if not remaining else "hypotheses_only")
