"""Evaluate draft bindings against the pinned request contract and the entire observed column."""
from collections import Counter, defaultdict
import re

from .approval import internal_sources
from .assistance import compound_index, confidence_tier, context_tokens, source_tokens, tokens, type_points
from .binding_generation import record_scope
from .catalog import schema_manifest
from .common import LPAError
from .discovery import discover
from .lineage import columns
from .mapping import scalar
from .mapping_context import corroborate
from .form_evidence import qualify, resolve as form_references
from .requirements import compile_requirements, lexical_issue
from .requirements_policy import IDENTIFIERS, ROLE_UIDS
from .schema_audit import audit_catalog
from .semantics import abbreviation, words as split_words


SCORER_VERSION = 3


def schema_exceptions(catalog, schema_root):
    if schema_manifest(schema_root) != catalog["source"]["schemas"]:
        raise LPAError("Request schema sources differ from the reviewed catalog")
    return {r["uid"]: r["status"] for r in audit_catalog(catalog, schema_root)["findings"]}


# Only read simple equality predicates emitted by the local requirements compiler.
# Never evaluate source workbook expressions or client strings as XPath.
PREDICATE = re.compile(r"\[(?:[\w:/]+/)?@?(?:\w+:)?(\w+)='([^']+)'\]")


def sample_check(column, types, spec, rule, values=None, path=None):
    """Return evidence labels only. Do not copy values or guessed translations to a report."""
    if len(types) != 1 or not column or types[0] in ("null", "array", "object"):
        return "Missing or mixed types", "Check presence and representation"
    transform = rule.get("transform", "identity")
    fmt = spec["format"].split()[0]
    from .conversions import CUSTOM, convert
    if transform == "date_iso" and fmt != "Date":
        return "Date conversion requires a date field","Check destination"
    if transform in ("decimal2","amount_ratio") and fmt != "Amount":
        return "Check decimal scale for this field", "Verify units and precision"
    if transform == "enum" and not spec["enums"]:
        return "Translation has no catalog enum", "Check translation target"
    if transform == "identity" and type_points(spec["format"], types)[0] != 25:
        if types != ["string"] or fmt not in ("Amount", "Percent", "Numeric", "Date"):
            return "Incompatible representation", "Check type or conversion"
    for index, (_,raw) in column.items():
        try:
            if transform in CUSTOM:
                siblings = {name:values.get(path.rsplit("/",1)[0]+"/"+name,{}).get(index,("",None))[1]
                            for name in rule.get("add_when",[])}
                text = convert(raw,rule,siblings)
            else:
                text = scalar(raw, transform, rule.get("enum_map"))
        except LPAError:
            return "Transformation failed", "Check code coverage or precision loss"
        issue = lexical_issue(text, spec)
        if text != text.strip() or (not text.isascii() and fmt in ("Numeric", "Amount", "Percent", "Date")):
            issue = "noncanonical_format"
        if issue:
            if issue == "unsupported_business_enum":
                return "Unsupported catalog code", "Supply a reviewed enum_map or correct the code"
            return issue.replace("_", " "), "Check format and units upstream"
    if transform != "identity":
        return "", "Verify supplied " + transform + " transformation"
    if fmt in ("Amount", "Percent"):
        return "", "Verify units and scale. Sample fits without conversion"
    return "", "Sample fits without conversion"


def discriminators(spec, path, siblings, values, rules):
    """Only a unique sibling in the same object, with identical record indices, can qualify a slot."""
    evidence = []
    for term, required in sorted(set(PREDICATE.findall(spec["parent"]))):
        keys = siblings.get(frozenset(tokens(term)), [])
        if not keys:
            continue
        if len(keys) != 1 or values[keys[0]].keys() != values[path].keys():
            return [], "Incomplete or competing " + term
        key = keys[0]
        rule = rules.get(key, {})
        try:
            if not all(scalar(raw, rule.get("transform", "identity"), rule.get("enum_map")) == required
                       for _, raw in values[key].values()):
                return [], "Conflicting " + term
        except LPAError:
            return [], "Unresolved " + term
        evidence.append(term)
    return evidence, ""


def name_match(words, target, spec, scope, parents):
    if words == target:
        return 60, "exact name"
    # Allow omitted context only when the application path or a matched collection supplies it.
    context = set(parents)
    if scope != "$":
        context.update(spec["record_words"])
    if spec["enums"] and spec["format"] == "Enumerated":
        context.add("type")
    if spec["format"] == "Boolean":
        context.add("indicator")
    if words and words < target and target - words <= context and (len(words) > 1 or
            words.isdisjoint({"name", "id", "value", "amount", "number", "code", "date", "count", "identifier"})):
        return 52, "name completed by record context"
    return round(35 * len(words & target) / len(words | target)), "partial name"


def assess(row, spec, field, scope, target, words, upstream, siblings, values, rules):
    path = row["path"]
    parents = context_tokens(path.rsplit("/", 1)[0].removesuffix("/*").split("/")[-1])
    name, basis = name_match(words, target, spec, scope, parents)
    if upstream == target and name < 54:
        name, basis = 54, "exact upstream name"
    blocker, hint = sample_check(values[path], row["types"], spec, rules.get(path, {}), values, path)
    matched, conflict = discriminators(spec, path, siblings, values, rules)
    excluded_context = bool(conflict.startswith("Conflicting ") or blocker == "Unsupported catalog code")
    if spec.get("schema_issue"):
        blocker = "Review XSD " + spec["schema_issue"].replace("_", " ")
        hint = "Reconcile workbook and local XSD before use"
    elif spec["uid"] in ROLE_UIDS and "DEAL" in spec["parts"]:
        excluded_context = True
        blocker = "Party role outside the borrower collection"
    elif spec["prohibited"] or spec["unused"] or spec["term"] == "AutomatedUnderwritingCaseIdentifier" or (
            spec["term"] == "LoanIdentifier" and IDENTIFIERS.get(spec["uid"]) == "Other"):
        blocker = "Unavailable or runtime-managed field"
    elif conflict:
        blocker = conflict
    # Scope is a hard filter. Passing type checks alone cannot raise a partial name into a draft.
    contextual = scope != "$" or bool(parents & target)
    evidence = {"name": name, "type": 0 if blocker else 25, "context": 5 if contextual else 0,
                "selector": 10 if matched else 0, "ambiguity": 0}
    score = min(100, sum(evidence.values()))
    reasons = [basis, "matching collection" if scope != "$" else "matching parent" if contextual else "root scope"]
    if matched:
        reasons.append("verified " + ", ".join(matched))
    reasons.append(blocker or "sample fits catalog format")
    return {**{k: field[k] for k in ("uid", "term", "context", "xpath", "conditionality", "source")},
            "field_key": field["key"], "format": spec["format"], "rank_score": score,
            "evidence": evidence, "confidence_basis": ", ".join(reasons), "status": "unreviewed",
            "constraint": blocker, "excluded_context": excluded_context, "transformation_review": hint}


def scoped_suggestions(data, catalog, suggestions, options, origins, exceptions, limit=5):
    """Re-rank the entire catalog after graph discovery, before limiting alternatives for display."""
    if not 1 <= limit <= 20:
        raise LPAError("Candidate limit must be from 1 to 20")
    graph = options["application_graph"]
    if not graph:
        return {**suggestions, "fields": [
            {**row, "draft_blocker": "Unresolved application graph", "candidates": [
                {**c, "confidence_score": min(79, c["confidence_score"]),
                 "confidence_tier": confidence_tier(min(79, c["confidence_score"]))}
                for c in row["candidates"]]} for row in suggestions["fields"]]}
    fields = {f["key"]: f for f in catalog["fields"]}
    compounds = compound_index(fields.values())
    forms = defaultdict(list)
    specs = {}
    index = defaultdict(list)
    abbreviations = defaultdict(list)
    exact_scopes = defaultdict(set)
    for spec in compile_requirements(catalog)["fields"]:
        specs[spec["field_key"]] = spec
        field = fields[spec["field_key"]]
        spec["schema_issue"] = exceptions.get(spec["uid"])
        scope, repeats = record_scope(field, graph)
        if repeats:
            start = min(spec["parts"].index(tag) for tag in repeats)
            spec["record_words"] = context_tokens("/".join(spec["parts"][start:]))
        target = tokens(spec["term"].split(":")[-1])
        label = (field.get("form_field_reference") or "").strip()
        if re.fullmatch(r"[A-Za-z][A-Za-z0-9 ]+", label):
            label_words = split_words(label)
            forms[scope, tuple(label_words)].append((spec,field,target))
            if (label_words[:2] == ["number","of"] and len(label_words) > 2
                    and spec["format"].split()[0] == "Numeric" and "count" in target):
                singular = tuple(next(iter(context_tokens(w))) for w in label_words[2:])
                if set(singular) <= target:
                    forms[scope, singular + ("count",)].append((spec,field,target))
        exact_scopes[frozenset(target)].add(scope)
        ordered=split_words(spec["term"].split(":")[-1])
        if len(ordered)>1:
            abbreviations[scope,ordered[0][0],len(ordered)].append((spec,field,target))
            if len(ordered)>=3:
                abbreviations[scope,ordered[0][0],1].append((spec,field,target))
        for word in target:
            index[scope, word].append((spec, field, target))
    references = form_references(options, fields, specs)
    values = columns(data)
    counts = {r["path"]: r["observations"] for r in discover(data)["fields"] if r["path"].endswith("/*")}
    siblings = defaultdict(lambda: defaultdict(list))
    for path in values:
        parent, key = path.rsplit("/", 1)
        siblings[parent][frozenset(source_tokens(key, compounds))].append(path)
    records = []
    special = internal_sources(options)
    claims = Counter()
    for source in suggestions["fields"]:
        path = source["path"]
        if path in special:
            records.append({**source, "candidates": [], "candidate_count": 0, "margin": None,
                            "draft_blocker": "Review internal use", "decision": "review_required"})
            continue
        parent, key = path.rsplit("/", 1)
        scope = "$"
        for wildcard in re.finditer(r"/\*(?=/|$)", path):
            scope = path[:wildcard.end()]
        words = source_tokens(key, compounds)
        paths = origins.get(path, [])
        upstream = source_tokens(paths[0].split("/")[-1], compounds) if len(paths) == 1 else set()
        expanded = tokens(options.get("glossary",{}).get(path,""))
        pool = {f["key"]: (s, f, t) for word in words | upstream | expanded for s, f, t in index[scope, word]
                if words & t or upstream == t or expanded == t}
        reference = references.get(path)
        if reference:
            spec = specs[reference]
            pool[reference] = spec, fields[reference], tokens(spec["term"].split(":")[-1])
        parts=split_words(key)
        form_hits = set()
        if parts and not expanded and not any(words == t or upstream == t for _,_,t in pool.values()):
            for spec, field, target in forms[scope, tuple(parts)]:
                form_hits.add(field["key"])
                pool[field["key"]] = (spec, field, target)
        inferred=set()
        if parts and not expanded and not any(words==t or upstream==t for _,_,t in pool.values()):
            for spec,field,target in abbreviations[scope,parts[0][0],len(parts)]:
                if abbreviation(key,field["term"]):
                    inferred.add(field["key"])
                    pool[field["key"]]=(spec,field,target)
        candidates = [assess(source, s, f, scope, t, words, upstream, siblings[parent], values,
                             options["transforms"]) for s, f, t in pool.values()]
        for c in candidates:
            if c["field_key"] in form_hits and c["evidence"]["name"] < 52:
                c["evidence"]["name"] = 48
                c["rank_score"] = min(79, sum(c["evidence"].values()))
                c["confidence_basis"] = "Matching workbook form label · " + c["confidence_basis"]
            elif c["field_key"] in inferred and c["evidence"]["name"]<52:
                c["evidence"]["name"]=45
                c["rank_score"]=min(79,sum(c["evidence"].values()))
                c["confidence_basis"]="Possible catalog abbreviation · "+c["confidence_basis"]
        # Client expansions remain subject to contradictory source evidence.
        conflict = False
        if expanded:
            conflict = any(c["evidence"]["name"]>=52 and pool[c["field_key"]][2]!=expanded for c in candidates)
            for c in candidates:
                if pool[c["field_key"]][2]==expanded and c["evidence"]["name"]<54:
                    c["evidence"]["name"]=55
                    c["rank_score"]=min(100,sum(c["evidence"].values()))
                    c["confidence_basis"]="Client glossary · "+c["confidence_basis"]
        form_conflict = qualify(candidates, reference, options["form_fields"][path]) if reference else ""
        # Keep a failing exact match visible ahead of unrelated, lexically valid fields.
        candidates.sort(key=lambda c: (c["evidence"]["name"] < 52, bool(c["constraint"]),
                                       -c["rank_score"], c["field_key"]))
        valid = [c for c in candidates if not c["constraint"]]
        margin = valid[0]["rank_score"] - valid[1]["rank_score"] if len(valid) > 1 else None
        strong = [c for c in valid if c["evidence"]["name"] >= 52]
        exact = [c for c in candidates if c["evidence"]["name"] in (54, 55, 60)]
        blocker = ""
        outside = any(scopes and scope not in scopes
                      for scopes in (exact_scopes.get(frozenset(words)), exact_scopes.get(frozenset(upstream))))
        if not candidates:
            blocker = "No matching name in this collection"
        elif form_conflict:
            blocker = form_conflict + " (" + options["form_fields"][path]["id"] + ")"
        elif conflict or (expanded and pool[candidates[0]["field_key"]][2]!=expanded):
            blocker = "Client glossary conflicts with source evidence"
        elif outside:
            blocker = "Exact name belongs to another record scope"
        elif (scope != "$" and len(values[path]) != counts.get(scope)
              and options["transforms"].get(path, {}).get("on_missing") != "omit"):
            blocker = "Field missing in some records. Review optionality"
        elif candidates[0]["constraint"]:
            blocker = candidates[0]["constraint"]
        elif len({frozenset(tokens(c["term"].split(":")[-1])) for c in exact}) > 1:
            blocker = "Conflicting upstream and workflow names"
        elif exact and not any(c in strong for c in exact):
            blocker = "Exact name fails contract checks"
        elif not strong and form_hits:
            blocker = "Verify workbook form label, meaning and units"
        elif not strong and inferred:
            blocker = "Verify catalog abbreviation and meaning"
        elif not strong or strong[0]["rank_score"] < 80:
            blocker = "Insufficient name or scope evidence"
        elif (len(strong) > 1 or (margin is not None and margin < 10)
              or any(c is not strong[0] and c["term"] == strong[0]["term"] and not c["excluded_context"]
                     for c in candidates)):
            blocker = "Competing catalog contexts"
        # Break only a display tie. A form containing the complete term offers a
        # more specific lead than a generic group label, never authority to draft.
        if (blocker == "Competing catalog contexts" and scope == parent and len(strong) > 1
                and len({c["term"] for c in strong}) == 1
                and len({c["rank_score"] for c in strong}) == 1):
            named = [c for c in strong if words and words == pool[c["field_key"]][2]
                     and words <= tokens(fields[c["field_key"]].get("form_field_reference") or "")]
            if len(named) == 1:
                named[0]["confidence_basis"] += ". Workbook form includes the full term. Verify context"
                candidates.remove(named[0])
                candidates.insert(0, named[0])
        if blocker == "Verify workbook form label, meaning and units":
            compatible = [c for c in valid if c["field_key"] in form_hits]
            if len(compatible) == 1:
                candidate, = compatible
                fmt = candidate["format"].split()[0]
                if ((fmt == "Enumerated" and source["types"] == ["string"])
                        or (fmt == "Numeric" and source["types"] == ["integer"] and "count" in words)):
                    # Only these representations can be corroborated without inferring units.
                    candidate["form_lead"] = True
                    claims[candidate["field_key"]] += 1
        claims.update(c["field_key"] for c in (exact or strong)
                      if not c["excluded_context"])
        records.append({**source, "margin": margin, "draft_blocker": blocker,
                        "candidate_count": len(candidates), "candidates": candidates,
                        "decision": "review_required" if candidates else "unmapped"})
    corroborate(records, specs, claims, values, special)
    for row in records:
        row["candidates"] = row["candidates"][:limit]
        if row["path"] in special or not row["candidates"]:
            continue
        best = row["candidates"][0]
        if not row["draft_blocker"] and claims[best["field_key"]] > 1:
            row["draft_blocker"] = "Multiple sources claim this key"
        for c in row["candidates"]:
            eligible = c is best and not row["draft_blocker"]
            # Remove context/selector credit where mutually inconsistent evidence
            # prevents choosing a target. Preserve the unadjusted rank for comparison.
            conflict = row["draft_blocker"].startswith(("Competing","Conflicting","Multiple sources","Client glossary conflicts"))
            penalty = c["evidence"]["context"] + c["evidence"]["selector"] if conflict else 0
            c["evidence"]["ambiguity"] = -penalty
            if penalty:
                c["confidence_basis"] += f". Conflicting evidence removes {penalty} context points"
            score = min(100 if eligible else 79, c["rank_score"]-penalty)
            c.update(confidence_score=score, confidence_tier=confidence_tier(score))
    return {**suggestions, "suggestion_format": 3, "scorer_version": SCORER_VERSION, "fields": records,
            "limitations": ["Ranks use names, source paths, workbook labels, sibling context, selectors and sample format checks.",
                            "Scores are not probabilities. Sample checks cannot establish business meaning or units.",
                            "Every draft requires explicit client approval."]}


def review_evidence(suggestions, options, observed_formats):
    """Freeze review guidance with the draft so workbook imports verify the exact evidence."""
    special = internal_sources(options)
    rows = []
    for row in suggestions["fields"]:
        path = row["path"]
        best = next(iter(row["candidates"]), {})
        state = special.get(path) or ("Select key" if row["draft_blocker"] else "Verify draft")
        if not best and path not in special:
            state = "No match"
        elif best.get("constraint"):
            state = "Resolve conflict"
        rows.append([path, state, best.get("field_key", ""), best.get("context", ""),
                     best.get("format", ""), observed_formats.get(path, ""),
                     best.get("transformation_review", ""), row["draft_blocker"] or best["confidence_basis"]])
    return rows
