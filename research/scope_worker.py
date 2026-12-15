"""Isolated synthetic worker. A pool is sealed before any answers are staged."""
import json
from hashlib import sha256
from pathlib import Path
import sys

if __name__=="__main__":
    sys.path.insert(0,str(Path.cwd()))

from concept_scope import alternatives, analyze, current, project
from semantic_proposal import require
from semantic_transfer import canonical


def read(name):
    return json.loads(Path(name+".json").read_bytes())


def save(name,data):
    with Path(name+".json").open("xb") as f:
        f.write((canonical(data)+"\n").encode())


def step(action, fingerprint):
    model, scopes = read("model"),read("scopes")
    if action=="freeze":
        save("pools",{k:alternatives(model,v) for k,v in scopes.items()})
        return
    require(sha256(Path("pools.json").read_bytes()).hexdigest()==fingerprint,"pool changed")
    pools = read("pools")
    facts,scenarios = read("facts"),read("scenarios")
    histories = read("histories") if action=="restore" else {}
    projections = {}
    for branch in scenarios:
        key = branch["id"]
        require(key not in projections and scopes[key]==branch["scope"],"wrong branch")
        if action=="restore":
            require(current(histories[key],model,facts,branch),"stale or changed snapshot")
        else:
            histories[key]=analyze(model,facts,branch)
        require(pools[key]==histories[key]["pool"],"predictions changed")
        projections[key] = project(histories[key])
    require(projections.keys()==histories.keys()==pools.keys(),"branch coverage")
    if action=="restore":
        require(read("predictions")==projections,"wrong projection")
    else:
        save("histories",histories)
        save("predictions",projections)


if __name__=="__main__":
    require(sys.argv[1] in ("freeze","run","restore"),"unknown operation")
    step(*sys.argv[1:])
