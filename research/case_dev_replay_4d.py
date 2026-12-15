"""Disposable development history only. No formal question sequence."""
from case_history_4d import apply, initial
from phase4_io import digest, check


def predict(data):
    state = initial()
    for event in data["events"]:
        check(event["event_id"].startswith("dev-"),"development only")
        state = apply(state,event)
    check(digest(state)==data["head"],"development replay")
    return state
