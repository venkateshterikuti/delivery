"""Recover a unique scope from repeated source records without a target-field mapping."""
from collections import defaultdict
from copy import deepcopy
from itertools import permutations

from .applicants import OWNER_TYPES, bind_graph
from .assistance import tokens
from .common import LPAError
from .mapping import MISSING, resolve


def segment(key):
    return key.replace("~", "~0").replace("/", "~1")


def columns(rows, predicate):
    if not rows or not all(isinstance(x, dict) for x in rows):
        return []
    return [k for k in sorted(rows[0]) if k and k != "*" and
            all(k in row and predicate(row[k]) for row in rows)]


def key_name(key):
    return bool(tokens(key) & {"id", "key", "identifier"})


def identifiers(rows):
    keys = [k for k in columns(rows, lambda x: type(x) in (str, int)) if key_name(k)]
    return [k for k in keys if len(tokens(k)) == 1] or keys


def lineage(evidence):
    """Match a declared composite FK to output traces. Do not infer actual query filters."""
    links = []
    traces = evidence.get("field_traces", [])
    tables = evidence.get("tables", [])
    for table in tables:
        for fk in table["foreign_keys"]:
            if sum(t["name"] == fk["table"] for t in tables) != 1:
                continue
            for src, dst in zip(fk["column"].split(","), fk["references"].split(",")):
                def outputs(owner, col):
                    return {t["output"] for t in traces if t.get("table") == owner and
                            t.get("column") == col.strip() and t.get("basis") == "direct"}
                for ref in sorted(outputs(table["name"], src)):
                    for key in sorted(outputs(fk["table"], dst)):
                        links.append((ref, key, table["name"], fk["table"], fk["column"], fk["references"]))
    return links


def ownership(samples, root, suggestions):
    # Only explicit owner arrays. Never infer responsibility from array positions.
    result = []
    for name, items in sorted(samples[0].items()):
        if name == root or not isinstance(items, list):
            continue
        source = "$/" + segment(name)
        owners = columns(items, lambda v: isinstance(v, list))
        if not owners:
            if items or any(s.get(name) for s in samples):
                return None
            continue
        kinds = set()
        for row in suggestions["fields"]:
            if row["path"].startswith(source + "/*/") and row["candidates"]:
                candidate = row["candidates"][0]
                if candidate["evidence"]["name"] >= 52 and candidate["evidence"]["type"]:
                    kinds.update(OWNER_TYPES.intersection(candidate["xpath"].split("/")))
        if len(kinds) != 1 or len(owners) != 1:
            return None
        result.append(dict(type=next(iter(kinds)), source=source, owners="@/" + segment(owners[0])))
    if len({g["type"] for g in result}) != len(result):
        return None
    return sorted(result, key=lambda g: g["type"])


def recover(samples, suggestions, evidence):
    """Require repeated, unambiguous record structure and validate every application."""
    if len(samples) < 2:
        return None, "Supply a second distinct capture or review the relationship paths."
    links = lineage(evidence)
    candidates = []
    first = samples[0]
    collections_by_sample = [{k for k, v in sample.items() if isinstance(v, list)} for sample in samples]
    if any(roots != collections_by_sample[0] for roots in collections_by_sample):
        return None, "Collection presence changes between captures. Confirm optional records and owners."
    for parent, people in sorted(first.items()):
        if not parent or not isinstance(people, list) or not people:
            continue
        collections = columns(people, lambda v: isinstance(v, list))
        if any(not isinstance(s.get(parent), list) or
               any(not isinstance(p, dict) or {k for k,v in p.items() if isinstance(v, list)} != set(collections)
                   for p in s[parent]) for s in samples):
            continue
        ids = identifiers(people)
        if len(ids) != 1 or len(collections) != 2:
            continue
        owners = ownership(samples, parent, suggestions)

        for jobs, pay in permutations(collections):
            positions = [j for p in people for j in p[jobs]]
            amounts = [i for p in people for i in p[pay]]
            job_ids = identifiers(positions)
            refs = [k for k in columns(amounts, lambda v: v is None or type(v) in (str, int)) if key_name(k)]
            flags = columns(amounts, lambda v: type(v) is bool)
            if len(job_ids) != 1 or len(refs) != 1 or len(flags) != 1:
                continue
            job_id, ref, flag = job_ids[0], refs[0], flags[0]
            # Positive and negative observations distinguish an employment flag
            # from unrelated booleans. A FK declaration is independent evidence.
            matched = [e for e in links if e[:2] == (ref, job_id)]
            if {a[flag] for a in amounts} != {True, False}:
                continue
            if not matched and not (tokens(ref) & tokens(job_id) and
                                    any(x["path"].startswith("$/" + segment(parent) + "/*/" + segment(jobs) + "/*/")
                                        and x["candidates"] and "EMPLOYER" in x["candidates"][0]["xpath"].split("/")
                                        and x["candidates"][0]["evidence"]["name"] >= 52
                                        for x in suggestions["fields"])):
                continue
            def pointer(key):
                return "@/" + segment(key)
            graph = dict(borrowers="$/" + segment(parent), borrower_id=pointer(ids[0]),
                         employers=pointer(jobs), incomes=pointer(pay), employer_id=pointer(job_id),
                         income_employer_id=pointer(ref), employment_indicator=pointer(flag), ownership=owners or [])
            counts = []
            try:
                for sample in samples:
                    item = deepcopy(sample)
                    bind_graph(item, graph, resolve, MISSING)
                    counts.append(len(item["__relationships"]))
            except LPAError:
                continue
            candidates.append((graph, dict(ownership_verified=owners is not None, links_per_capture=counts, foreign_keys=[list(v) for v in matched],
                                          basis="Scoped identifiers, boolean and nullable reference, explicit owners. Verify joins and units.")))
    if len(candidates) == 1:
        graph, detail = candidates[0]
        if not detail["ownership_verified"]:
            return None, {**detail, "partial_structure": graph,
                          "question":"Confirm each shared record type and its borrower ownership array."}
        return graph, detail
    return None, "Identify the borrower, employer, income reference, employment flag and explicit owner arrays."
