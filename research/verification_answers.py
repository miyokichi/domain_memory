"""Private synthetic answer side. Only one requested response crosses the pipe."""
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import sys


def patterns(questions):
    return {sha256(bytes(bits)).hexdigest()[:12]:dict(zip(sorted(questions),
            ["include" if bit else "exclude" for bit in bits]))
            for bits in product(range(2),repeat=len(questions))}


if __name__=="__main__":
    branches = json.loads(Path("answers.json").read_bytes())
    worlds = patterns(next(iter(branches.values()))) if sys.argv[1]=="stress" else {}
    print(json.dumps([sorted(branches),sorted(worlds)]),flush=True)
    for line in sys.stdin:
        w,q = json.loads(line)
        table = branches if w in branches else worlds
        print(json.dumps(table[w][q]),flush=True)
