"""Resolve client-declared form identifiers against the current scoped workbook."""
from collections import defaultdict
import re

from .approval import internal_sources
from .common import LPAError


def validate(options, paths):
    entries = options.get("form_fields", {})
    if not isinstance(entries, dict) or not set(entries) <= paths:
        raise LPAError("Form references require observed workflow pointers")
    if not entries:
        return
    if not options.get("application_graph") or set(entries) & internal_sources(options).keys():
        raise LPAError("Form references require a resolved graph and nonstructural paths")
    for entry in entries.values():
        if (not isinstance(entry, dict) or set(entry) != {"id", "format"}
                or not isinstance(entry["id"], str) or not isinstance(entry["format"], str)
                or not re.fullmatch(r"[A-Za-z0-9]+(?:\.[A-Za-z0-9]+)+", entry["id"])
                or not re.fullmatch(r"[A-Za-z]+", entry["format"])):
            raise LPAError("Supply a form field id and a single catalog format for each reference")


def resolve(options, fields, specs):
    from .binding_generation import record_scope
    if not options.get("form_fields"):
        return {}
    index = defaultdict(set)
    for key, field in fields.items():
        scope, _ = record_scope(field, options["application_graph"])
        for identifier in (field.get("form_field_id") or "").split("|"):
            index[scope, identifier.strip(), specs[key]["format"].split()[0]].add(key)
    selections = {}
    for path, entry in options["form_fields"].items():
        scope = path.rsplit("/*/", 1)[0]+"/*" if "/*/" in path else "$"
        keys = index[scope, entry["id"], entry["format"]]
        if len(keys) != 1:
            raise LPAError("Unknown, ambiguous or out-of-scope form reference at " + path)
        selections[path], = keys
    return selections


def qualify(candidates, key, entry):
    """Keep alternatives visible. Never substitute for a failed or contradictory match."""
    chosen = next(c for c in candidates if c["field_key"] == key)
    if any(c["evidence"]["name"] >= 52 and c["term"] != chosen["term"] for c in candidates):
        return "Conflicting form reference and source evidence"
    if chosen["constraint"] or chosen["excluded_context"]:
        return "Conflicting form reference. " + (chosen["constraint"] or "Check record context")
    for candidate in candidates:
        if candidate is not chosen and candidate["term"] == chosen["term"]:
            candidate.update(excluded_context=True, constraint="Different form identifier")
    chosen["evidence"]["name"] = max(55, chosen["evidence"]["name"])
    chosen["rank_score"] = min(100, sum(chosen["evidence"].values()))
    chosen["confidence_basis"] = (f'Client form {entry["id"]} ({entry["format"]}) · '
                                  + chosen["confidence_basis"])
    return ""


def from_columns(supplied, evidence):
    """Project a local data dictionary through unique direct SQL or declared service reads."""
    if not isinstance(supplied, dict) or "form_columns" not in supplied:
        return supplied
    from .field_lineage import direct_columns
    columns = supplied["form_columns"]
    fields = supplied.get("form_fields", {})
    if not isinstance(columns, list) or not columns or not isinstance(fields, dict):
        raise LPAError("Supply a list of form columns and a workflow pointer dictionary")
    fields = dict(fields)
    routes = direct_columns(evidence)
    for row in columns:
        if (not isinstance(row, dict) or set(row) != {"table","column","id","format"}
                or not all(isinstance(v,str) and v.strip() for v in row.values())):
            raise LPAError("Each form column requires table, column, id and format")
        path = routes.get((row["table"],row["column"]))
        if not path or path in fields:
            raise LPAError("Form column needs one unambiguous, unconverted projection and no duplicate path")
        fields[path] = {k:row[k] for k in ("id","format")}
    return {**{k:v for k,v in supplied.items() if k != "form_columns"}, "form_fields":fields}
