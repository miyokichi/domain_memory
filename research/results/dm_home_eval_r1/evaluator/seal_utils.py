from pathlib import Path
import hashlib
import json


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(obj):
    return json.dumps(
        obj,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False
    ).encode("utf-8")


def seal(root, files, stage, previous=None):
    root = Path(root).resolve(strict=True)
    manifest = {}

    for name in sorted(files):
        rel = Path(name)

        if rel.is_absolute() or ".." in rel.parts:
            raise ValueError("invalid path")

        current = root

        for part in rel.parts:
            current = current / part

            if current.is_symlink():
                raise ValueError("symlink rejected")

            if hasattr(current, "is_junction"):
                if current.is_junction():
                    raise ValueError("junction rejected")

        path = current.resolve(strict=True)

        if not path.is_relative_to(root):
            raise ValueError("outside root")

        if not path.is_file():
            raise ValueError("file required")

        key = rel.as_posix()

        if key in manifest:
            raise ValueError("duplicate path")

        raw = path.read_bytes()

        manifest[key] = {
            "sha256": digest(raw),
            "bytes": len(raw)
        }

    body = {
        "stage": stage,
        "previous": previous,
        "files": manifest
    }

    return {
        "body": body,
        "sha256": digest(canonical(body))
    }


def save_new(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("xb") as f:
        f.write(canonical(obj))


def verify(root, record, expected_digest):
    body = record["body"]

    if record["sha256"] != expected_digest:
        raise ValueError("unexpected seal")

    if digest(canonical(body)) != expected_digest:
        raise ValueError("seal modified")

    actual = seal(
        root,
        list(body["files"]),
        body["stage"],
        body["previous"]
    )

    if actual != record:
        raise ValueError("content modified")

    return True
