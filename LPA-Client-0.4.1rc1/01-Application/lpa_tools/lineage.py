"""Infer candidate origins from two authorized samples in memory. Persist paths only."""
from collections import Counter, defaultdict
from datetime import date
import re
from .common import LPAError
from .mapping import scalar


def columns(data):
    result = defaultdict(dict)
    def visit(value, path, indices):
        if isinstance(value, dict):
            for key, child in value.items():
                visit(child, path + "/" + key.replace("~", "~0").replace("/", "~1"), indices)
        elif isinstance(value, list):
            for i, child in enumerate(value):
                visit(child, path + "/*", indices + (i,))
        else:
            result[path][indices] = (type(value).__name__, value)
    visit(data, "$", ())
    return result


def suffix(left, right):
    score = 0
    for a, b in zip(reversed(left.split("/")), reversed(right.split("/"))):
        if a != b:
            break
        score += a != "*"
    return score


def formatted_column(col, transform):
    """Recognize exact representation changes only. Never infer scale, currency or rounding."""
    if len({value for _, value in col.values()}) < 2 or len({kind for kind, _ in col.values()}) != 1:
        return None
    out = {}
    for index, (kind, value) in col.items():
        if kind not in ("str", "int"):
            return None
        text = str(value)
        try:
            if transform == "decimal2" and re.fullmatch(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?", text):
                rendered = scalar(value, "decimal2")
            elif transform == "compact date to ISO" and re.fullmatch("[0-9]{8}", text):
                rendered = date(int(text[:4]), int(text[4:6]), int(text[6:])).isoformat()
            else:
                return None
        except ValueError:
            return None
        out[index] = ("str", rendered)
    if len(set(out.values())) != len(set(col.values())) or out == col:
        return None
    return out


def infer_origins(raw, data):
    origins, joins, _ = infer_lineage(raw, data, recognize_formats=False)
    return origins, joins


def infer_lineage(raw, data, *, recognize_formats=True):
    source, target = columns(raw), columns(data)
    signatures = defaultdict(list)
    def signature(col):
        return frozenset(Counter(col.values()).items())
    for path, col in source.items():
        signatures[signature(col)].append(path)
    result, used = {}, set()
    for path, col in target.items():
        pool = signatures[signature(col)]
        scores = {p: suffix(path, p) for p in pool}
        best = max(scores.values(), default=0)
        choices = [p for p in pool if scores[p] == best]
        if len(choices) == 1 and choices[0] not in used and (scores[choices[0]] or (
                len(col) > 1 and len(set(col.values())) == len(col) and all(v[1] is not None for v in col.values()))):
            result[path] = choices
            used.update(choices)
    changes = {}
    if recognize_formats:
        # Match a single same-name source before testing complete record alignment below.
        formatted = defaultdict(list)
        for src in sorted(source.keys() - used):
            for transform in ("decimal2", "compact date to ISO"):
                col = formatted_column(source[src], transform)
                if col:
                    formatted[src.split("/")[-1], signature(col)].append((src, transform, col))
        for dst in sorted(target.keys() - result.keys()):
            possible = formatted[dst.split("/")[-1], signature(target[dst])]
            if len(possible) == 1:
                src, transform, col = possible[0]
                if src in used:
                    raise LPAError("Competing formatted origins. Supply reviewed --origins.")
                changes[dst] = transform
                result[dst] = [src]
                source[src] = col
                used.add(src)
    joins = []
    # A flat child table may carry the parent key even though the projection nests records.
    # Compare complete child records by owner, including duplicates and optional columns.
    for path in sorted(set(source) - used):
        if "/*/" not in path:
            continue
        table = path.rsplit("/*/", 1)[0] + "/*/"
        children = [(dst, src[0]) for dst, src in result.items()
                    if src[0].startswith(table) and dst.count("/*/") == 2]
        if not children:
            continue
        parents = {dst.rsplit("/*/", 1)[0].rsplit("/*/", 1)[0] + "/*/" for dst, _ in children}
        if len(parents) != 1:
            continue
        candidates = []
        for key, col in target.items():
            if key in changes or key not in result or key.count("/*/") != 1 or not key.startswith(next(iter(parents))):
                continue
            if len(set(col.values())) != len(col) or not set(source[path].values()) <= set(col.values()):
                continue
            if not all(v[0] in ("str", "int") for v in col.values()):
                continue
            def records(indices, owner, values, side):
                return Counter((owner(i), tuple(values[pair[side]].get(i) for pair in children)) for i in indices)
            raw_indices = set().union(*(source[src] for _, src in children))
            child_indices = set().union(*(target[dst] for dst, _ in children))
            if (raw_indices == set(source[path])
                    and records(raw_indices, source[path].get, source, 1)
                    == records(child_indices, lambda i: col.get(i[:-1]), target, 0)):
                candidates.append(key)
        if len(candidates) == 1:
            key = candidates[0]
            result[key].append(path)
            used.add(path)
            joins.append({"foreign_key": path, "parent": key, "collection": children[0][0].rsplit("/*/", 1)[0]})
    # Column equality is insufficient when values move between records. Preserve
    # all coordinates unless an owner-key comparison proved the joined records.
    for dst, paths in result.items():
        src = paths[0]
        if source[src] == target[dst]:
            continue
        if any(dst.startswith(j["collection"] + "/*/") and
               src.startswith(j["foreign_key"].rsplit("/*/", 1)[0] + "/*/") for j in joins):
            continue
        if dst.count("/*") == src.count("/*") + 1 and {
                (0,) + i: v for i, v in source[src].items()} == target[dst]:
            continue
        raise LPAError("Record alignment changed at " + dst + ". Check the adapter and supply reviewed --origins.")
    missing = sorted(set(target) - result.keys())
    unused = sorted(source.keys() - used)
    if missing or unused:
        raise LPAError("Cannot infer unique origins. Supply --origins after reviewing these paths: " +
                       ", ".join((missing + unused)[:12]))
    return result, joins, changes
