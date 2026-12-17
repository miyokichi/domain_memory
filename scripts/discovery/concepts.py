"""Grounded names and distinctions that travel with a reviewed model version."""
import re
import unicodedata

from .common import many, obj, require, text


def _name(label):
    label = unicodedata.normalize("NFKC", label).casefold()
    return re.sub(r"\s+", "", label)


def check_concepts(model):
    fields = {s["name"] for s in model["inputs"]} | {"items." + s["name"] for s in model.get("items", [])}
    used, aliases = set(), {}
    for concept in many(model.get("concepts", []), "concepts", 0, 64):
        obj(concept, ("field", "relation", "citations"), ("aliases", "distinct"))
        name = text(concept["field"], "field", 64)
        require(name in fields and name not in used, "invalid_concept_field", name)
        used.add(name)
        text(concept["relation"], "relation", 1000)
        many(concept["citations"], "citations", 1, 8)
        words = set()
        for kind in ("aliases", "distinct"):
            for word in many(concept.get(kind, []), kind, 0, 24):
                norm = _name(text(word, kind, 160))
                require(norm not in words, "conflicting_concept", word)
                words.add(norm)
                if kind == "aliases":
                    require(norm not in aliases, "conflicting_concept", word)
                    aliases[norm] = name


def concept_for(model, group, name):
    field = ("items." if group == "items" else "") + name
    return next((c for c in model.get("concepts", []) if c["field"] == field), None)


def check_header(model, group, spec, label):
    """Block a known excluded column. A possible synonym still needs local review."""
    concept = concept_for(model, group, spec["name"])
    names = {_name(label)}
    if spec.get("unit"):
        suffix = _name(spec["unit"])
        for mark in ("(" + suffix + ")", "[" + suffix + "]"):
            if _name(label).endswith(mark):
                names.add(_name(label)[:-len(mark)])
    if concept:
        require(not names.intersection(_name(w) for w in concept.get("distinct", [])),
                "excluded_concept", f"{spec['meaning']} / {label}")
    for other in model.get("concepts", []):
        if other != concept:
            require(not names.intersection(_name(w) for w in other.get("aliases", [])),
                    "wrong_concept", f"{label} → {other['field']}")
