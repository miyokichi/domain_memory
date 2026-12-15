"""Controlled arm only. Resolve missing evidence after the model has finished choosing."""
from time import perf_counter

from investigation import Investigation, cases, finish
from replay_handoff import read
from review_response import OUT, checksum, save
from semantic_proposal import require
from semantic_transfer import canonical


def recheck(run, prior):
    if run["error"] or run["attempts"] or run["evidence"] or not run["body"]:
        return None
    start = perf_counter()
    state = Investigation(run["initial"], prior, True)
    if state.evidence:
        return None
    # A completed but unsupported answer is not sufficient evidence. Independently
    # read the pinned current target, then validate the unmodified proposal again.
    failure = None
    try:
        state.request({k:state.q[k] for k in ("id","cell")})
    except (OSError,TypeError,ValueError,KeyError) as exc:
        failure = type(exc).__name__
    final = finish(state.evidence,run["body"],failure)
    return dict(origin="harness_lookup", reads=state.reads, actions=state.events,
                evidence=state.evidence, final=final, seconds=round(perf_counter()-start,4))


def guard(folder):
    source = folder / "r3"
    manifest = read(source / "manifest.json")
    report = {}
    for trial, ctx, prior in cases():
        name = "controlled-"+trial["trial"]+".json"
        require(checksum(source/name)==manifest["files"][name], "unsealed trial")
        raw = read(source/name)
        require(canonical(raw["initial"])==canonical(ctx), "unexpected scope")
        check = recheck(raw,prior)
        if check:
            report[name] = check
    return save(folder/"rechecks.json",dict(source_sha256=checksum(source/"manifest.json"),
                                            records=report,model_calls=0))


if __name__ == "__main__":
    print(guard(OUT))
