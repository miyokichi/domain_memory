"""Small JSON and error boundary shared by the local operator and MCP."""
from hashlib import sha256
import json
import math
import re


class Problem(ValueError):
    """A user-correctable problem, not a business decision."""

    def __init__(self, code, detail=""):
        self.code, self.detail = code, detail
        super().__init__(f"{code}: {detail}" if detail else code)

    def report(self):
        return {"error": self.code, "detail": self.detail}


def require(ok, code, detail=""):
    if not ok:
        raise Problem(code, detail)


def text(value, field, limit=500):
    require(type(value) is str and value.strip() and "\x00" not in value and len(value) <= limit,
            "invalid_text", field)
    return value


def identifier(value, field):
    require(type(value) is str and re.fullmatch("[a-z][a-z0-9_]{0,47}", value),
            "invalid_identifier", field)
    return value


def obj(value, required, optional=(), field="object"):
    require(isinstance(value, dict), "expected_object", field)
    missing = set(required) - value.keys()
    extra = value.keys() - set(required) - set(optional)
    require(not missing, "missing_keys", f"{field} {sorted(missing)}")
    require(not extra, "unexpected_keys", f"{field} {sorted(extra)}")
    return value


def many(value, field, lo=1, hi=24):
    require(type(value) is list and lo <= len(value) <= hi, "invalid_list", f"{field} ({lo}..{hi})")
    return value


def number(value):
    return type(value) in (int, float) and abs(value) <= 2**53 - 1 and math.isfinite(value)


def encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def digest(value):
    return sha256(encode(value).encode("utf-8")).hexdigest()


def decode(value):
    def unique(pairs):
        row = dict(pairs)
        require(len(pairs) == len(row), "duplicate_json_key")
        return row

    try:
        result = json.loads(value, object_pairs_hook=unique)
        encode(result).encode("utf-8")
        return result
    except Problem:
        raise
    except (ValueError, TypeError, RecursionError) as exc:
        raise Problem("invalid_json") from exc
