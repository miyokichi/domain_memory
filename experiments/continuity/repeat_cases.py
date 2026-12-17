"""Shared raw input generator. No models, operator examples or reference labels."""
import csv
from io import StringIO
from random import Random

SIZE, GROUPS = 50, 20


def cases(group):
    rng = Random(1831 + group)
    out = StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["伝票番号", "当日搬入数（枚）", "当日受領数（枚）"])
    for i in range(SIZE):
        value = {3: 0, 7: "", 11: 18, 13: 19, 17: -1, 33: 20}.get(i, rng.randrange(98))
        writer.writerow([f"R{1+SIZE*group+i:04d}", "" if i == 41 else rng.randrange(60), value])
    return out.getvalue().strip()
