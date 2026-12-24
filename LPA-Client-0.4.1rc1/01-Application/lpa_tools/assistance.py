"""Conservative mapping candidates and explicit requirement-coverage reports."""
import re
from collections import Counter, defaultdict

from .approval import internal_sources
from .catalog import check_catalog
from .common import LPAError
from .discovery import discover
from .mapping import init_profile
from .gaps import scoped_sources

TYPE_COMPATIBILITY = {
    "boolean": {"strict": {"boolean"}, "loose": {"string"}},
    "numeric": {"strict": {"integer", "number"}, "loose": {"string"}},
    "date": {"strict": set(), "loose": {"string"}},
    "string": {"strict": {"string"}, "loose": {"integer", "number", "boolean"}},
}


def tokens(value):
    value = re.sub(r"([A-Z])([A-Z][a-z])", r"\1 \2", value)
    return set(re.findall(r"[a-z0-9]+", re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", value).lower()))


def context_tokens(value):
    return {word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss")
            else word for word in tokens(value)}


def format_category(field_format):
    label = field_format.split()[0] if field_format else ""
    if label == "Boolean":
        return "boolean"
    if label in ("Amount", "Numeric", "Percent"):
        return "numeric"
    if label == "Date":
        return "date"
    if label in ("String", "Enumerated"):
        return "string"
    return None


def type_points(field_format, observed_types):
    observed = set(observed_types) - {"null"}
    rule = TYPE_COMPATIBILITY.get(format_category(field_format))
    if not observed or rule is None:
        return 0, "unknown type"
    if observed <= rule["strict"]:
        return 25, "compatible type"
    if observed <= rule["strict"] | rule["loose"]:
        return 4, "check conversion or format"
    return 0, "incompatible types"


def confidence_tier(score):
    return "high" if score >= 80 else "medium" if score >= 50 else "low"


def compound_index(fields):
    """Restore lost case boundaries only for a complete, unambiguous catalog spelling."""
    spellings = defaultdict(set)
    for field in fields:
        term = field["term"].split(":")[-1]
        spellings[term.lower()].add(frozenset(tokens(term)))
    return {name: next(iter(choices)) for name, choices in spellings.items() if len(choices) == 1}


def source_tokens(name, compounds):
    if name.isascii() and name.isalnum() and (name.isupper() or name.islower()):
        return compounds.get(name.lower(), tokens(name))
    return tokens(name)


def rank_fields(source, index, term_counts, compounds):
    parts = source["path"].removesuffix("/*").split("/")
    words = source_tokens(parts[-1], compounds)
    parents = [context_tokens(p) for p in reversed(parts[1:-1]) if p != "*"]
    candidates = []
    for field, target, context in index:
        shared = words & target
        if not shared:
            continue
        exact = words == target
        name = 60 if exact else round(39 * len(shared) / len(words | target))
        kind, type_reason = type_points(field["format"], source["types"])
        scope = 0
        if parents:
            if parents[0] & context:
                scope = 15
            elif parents[0] & target:
                scope = 10
            elif any(parent & context for parent in parents[1:]):
                scope = 5
        duplicate = exact and term_counts[target] > 1
        # Repeated terms are different catalog slots, even when a parent helps rank them.
        score = name + kind + scope
        if duplicate:
            score -= 21
        reason = ["exact tokens" if exact else "partial name", type_reason]
        if scope:
            reason.append("parent context" if scope >= 10 else "ancestor context")
        if duplicate:
            reason.append("repeated catalog term")
        candidates.append({"field_key": field["key"], "uid": field["uid"], "term": field["term"],
                           "xpath": field["xpath"], "context": field["context"], "format": field["format"],
                           "conditionality": field["conditionality"], "source": field["source"],
                           "rank_score": score, "evidence": {"name": name, "type": kind,
                               "context": scope, "ambiguity": -21 if duplicate else 0},
                           "confidence_basis": ", ".join(reason), "status": "unreviewed"})
    candidates.sort(key=lambda r: (-r["rank_score"], r["field_key"]))
    for item in candidates:
        item["confidence_score"] = item["rank_score"]
        item["confidence_tier"] = confidence_tier(item["confidence_score"])
    return candidates


def suggest_mappings(data, catalog, limit=5):
    check_catalog(catalog)
    if not 1 <= limit <= 20:
        raise LPAError("Candidate limit must be from 1 to 20")
    index = [(f, frozenset(tokens(f["term"].split(":")[-1])),
              context_tokens(f["context"] + "/" + f["xpath"]))
             for f in catalog["fields"]]
    compounds = compound_index(catalog["fields"])
    term_counts = Counter(term for _, term, _ in index)
    fields = discover(data)["fields"]
    records = []
    for source in fields:
        if not set(source["types"]) - {"array", "object"}:
            continue
        candidates = rank_fields(source, index, term_counts, compounds)
        margin = candidates[0]["rank_score"] - candidates[1]["rank_score"] if len(candidates) > 1 else None
        records.append({**source, "candidates": candidates[:limit], "margin": margin,
                        "candidate_count": len(candidates), "decision": "review_required" if candidates else "unmapped"})
    # Check competition across the entire sample, independent of source order and display limit.
    claims = Counter(r["candidates"][0]["field_key"] for r in records
                     if r["candidates"] and r["candidates"][0]["evidence"]["name"] == 60)
    for row in records:
        row["draft_blocker"] = ""
        if not row["candidates"]:
            row["draft_blocker"] = "No matching name tokens"
            continue
        best = row["candidates"][0]
        evidence = best["evidence"]
        if row["margin"] is not None and row["margin"] < 10:
            row["draft_blocker"] = "Tied or close candidates"
        elif evidence["ambiguity"]:
            row["draft_blocker"] = "Repeated catalog term"
        elif evidence["type"] != 25:
            row["draft_blocker"] = "Verify type and format"
        elif evidence["name"] == 60 and claims[best["field_key"]] > 1:
            row["draft_blocker"] = "Multiple sources claim this key"
        if row["draft_blocker"] and best["confidence_score"] >= 80:
            best.update(confidence_score=79, confidence_tier="medium",
                        confidence_basis=best["confidence_basis"] + ", " + row["draft_blocker"])
    return {"suggestion_format": 2, "shape": {f["path"]: f["types"] for f in fields},
            "catalog_id": catalog["catalog_id"], "fields": records, "auto_confirmed": 0,
            "limitations": ["Scores rank name, type and path evidence. They are not probabilities.",
                            "A sample cannot establish optionality, units, enum validity or full coverage.",
                            "No suggestion grants approval."]}


def mapping_audit(suggestions, profile, catalog):
    """Report source-field mapping completeness and reviewed mapping state."""
    check_catalog(catalog)
    if suggestions.get("catalog_id") != catalog["catalog_id"]:
        raise LPAError("Mapping suggestions are pinned to a different catalog")
    if profile and profile.get("catalog_id") != catalog["catalog_id"]:
        raise LPAError("Mapping profile is pinned to a different catalog")
    mappings = (profile or {}).get("mappings", {})
    reviewed_sources = (profile or {}).get("reviewed_sources", {})
    catalog_keys = {field["key"] for field in catalog["fields"]}
    by_source = {}
    paths = scoped_sources(profile or {}, bound_only=True)
    special = internal_sources(profile or {})
    for name, mapping in mappings.items():
        for source in paths.get(name, ()):
            by_source.setdefault(source, []).append({
                "mapping": name, "status": mapping.get("status"), "field_key": mapping.get("field_key"),
                "confidence_score": mapping.get("confidence_score"), "confidence_tier": mapping.get("confidence_tier"),
            })

    source_records = []
    confidence_counts = {"high": 0, "medium": 0, "low": 0, "missing": 0}
    status_counts = {"confirmed": 0, "auto_mapped": 0, "unreviewed": 0, "other": 0}
    for source in suggestions.get("fields", []):
        path = source["path"]
        matches = by_source.get(path, [])
        best = (source.get("candidates") or [None])[0]
        review = reviewed_sources.get(path, {})
        if review.get("decision") == "confirm":
            if review.get("field_key") not in catalog_keys:
                raise LPAError(f"Reviewed source {path} references an unknown catalog field")
            state = "mapped" if any(m["field_key"] == review["field_key"] for m in matches) else "reviewed_unbound"
        elif path in special and not matches:
            state = special[path] if review.get("decision") == special[path] else "unresolved_internal_use"
        elif review.get("decision") == "exclude":
            state = "excluded"
        elif matches:
            state = "mapped"
        elif not source.get("candidates"):
            state = "unresolved_no_candidate"
        else:
            state = "unresolved_review_required"
        source_records.append({
            "path": path, "name": path.rsplit("/", 1)[-1] or path, "state": state,
            "reviewed_field_key": review.get("field_key"), "mappings": matches,
            "best_candidate_confidence": best.get("confidence_score") if best else None,
            "best_candidate_tier": best.get("confidence_tier") if best else None,
        })
        tier = best.get("confidence_tier") if best else None
        confidence_counts[tier if tier in confidence_counts else "missing"] += 1

    for mapping in mappings.values():
        status = mapping.get("status")
        status_counts[status if status in status_counts else "other"] += 1

    excluded_sources = set((profile or {}).get("excluded_sources", []))
    for row in source_records:
        if row["path"] in excluded_sources and row["path"] not in reviewed_sources:
            row["state"] = "excluded" if not row["mappings"] else "mapped"
    observed_paths = {row["path"] for row in source_records}
    unresolved = [row for row in source_records if row["state"].startswith("unresolved")]
    reviewed_unbound = [row for row in source_records if row["state"] == "reviewed_unbound"]
    conflicting_review = [row for row in source_records if row["state"] == "excluded" and row["mappings"]]
    required_fields = [field for field in catalog["fields"] if field.get("conditionality") == "R"]
    mapped_by_key = {}
    for mapping in mappings.values():
        mapped_by_key.setdefault(mapping.get("field_key"), []).append(mapping.get("status"))
    missing_required = [
        {"field_key": field["key"], "term": field["term"]}
        for field in required_fields if "confirmed" not in mapped_by_key.get(field["key"], [])
    ]
    unused = [
        {"mapping": name, "field_key": mapping.get("field_key"), "source": mapping.get("source")}
        for name, mapping in mappings.items()
        if mapping.get("source") is not None and paths.get(name, set()).isdisjoint(observed_paths)
        and mapping.get("on_missing") != "omit"
        and not all(path.startswith("$/__lpa/") for path in paths.get(name, ()))
    ]
    review_status = "pass" if not unresolved and not any(
        value for key, value in status_counts.items() if key != "confirmed"
    ) else "review_required"
    status = "pass" if review_status == "pass" and not any((reviewed_unbound, conflicting_review, missing_required, unused)) else "review_required"
    return {
        "mapping_audit_format": 1, "catalog_id": catalog["catalog_id"], "status": status,
        "review_status": review_status, "source_field_count": len(source_records),
        "source_field_counts": {
            "operand": sum(row["state"] == "operand" for row in source_records),
            "relationship": sum(row["state"] == "relationship" for row in source_records),
            "lifecycle": sum(row["state"] == "lifecycle" for row in source_records),
            "mapped": sum(row["state"] == "mapped" for row in source_records),
            "reviewed_unbound": len(reviewed_unbound), "unresolved": len(unresolved),
            "intentionally_excluded": sum(row["state"] == "excluded" for row in source_records),
        },
        "mapping_counts": status_counts, "confidence_counts": confidence_counts,
        "required_catalog_field_count": len(required_fields), "missing_required_catalog_fields": missing_required,
        "unused_mappings": unused, "unresolved_fields": unresolved, "reviewed_unbound_fields": reviewed_unbound,
        "conflicting_review_fields": conflicting_review, "fields": source_records,
        "limitations": [
            "Reviewed source decisions do not establish XML bindings. Unbound fields require scope and template review.",
            "Only catalog fields marked R count as required. Review conditional fields separately.",
            "Intentional exclusions require a recorded client decision.",
        ],
    }


def auto_map_profile(data, catalog, client_id, min_confidence=80):
    """Draft only unambiguous mappings. Human confirmation is still required."""
    return draft_from_suggestions(suggest_mappings(data, catalog, limit=2), catalog, client_id, min_confidence)


def draft_from_suggestions(suggestions, catalog, client_id, min_confidence=80):
    if not 0 <= min_confidence <= 100:
        raise LPAError("min_confidence must be from 0 to 100")
    profile = init_profile(client_id, catalog)
    eligible = [row for row in suggestions["fields"] if row["candidates"] and not row["draft_blocker"]
                and row["candidates"][0]["confidence_score"] >= min_confidence]
    claims = Counter(row["candidates"][0]["field_key"] for row in eligible)
    auto_mapped = 0
    for source in eligible:
        best = source["candidates"][0]
        if claims[best["field_key"]] != 1:
            continue
        name = source["path"].rsplit("/", 1)[-1] or source["path"]
        mapping_name = name
        suffix = 2
        while mapping_name in profile["mappings"]:
            mapping_name = f"{name}-{suffix}"
            suffix += 1
        profile["mappings"][mapping_name] = {
            "field_key": best["field_key"], "status": "auto_mapped",
            "reason": f"Draft from name, type and path evidence (score {best['confidence_score']}); requires human confirmation before use.",
            "source": source["path"], "confidence_score": best["confidence_score"],
            "confidence_tier": best["confidence_tier"], "confidence_basis": best["confidence_basis"],
            "on_missing": "omit",
        }
        auto_mapped += 1
    return {"auto_map_format": 1, "catalog_id": catalog["catalog_id"], "client_id": client_id,
            "profile": profile, "auto_mapped": auto_mapped, "unresolved_fields": len(suggestions["fields"]) - auto_mapped,
            "min_confidence": min_confidence, "limitations": [
                "Auto-mapped entries require explicit human confirmation before rendering.",
                "Fields with no candidates, low confidence or a tie are left unmapped for the gap document."]}


def confirm_mapping(profile, name, reason):
    if name not in profile.get("mappings", {}):
        raise LPAError(f"No mapping named {name} in this profile")
    if not isinstance(reason, str) or not reason.strip():
        raise LPAError("Confirming a mapping requires an explicit, non-empty reason")
    mapping = dict(profile["mappings"][name])
    mapping["status"] = "confirmed"
    mapping["reason"] = reason.strip()
    return {**profile, "mappings": {**profile["mappings"], name: mapping}}


def coverage(catalog, ruleset, profile=None):
    check_catalog(catalog)
    if ruleset.get("catalog_id") != catalog["catalog_id"]:
        raise LPAError("Coverage rules must be pinned to this catalog")
    if profile and profile.get("catalog_id") != catalog["catalog_id"]:
        raise LPAError("Coverage profile must be pinned to this catalog")
    rows = {}
    for rule in ruleset["rules"]:
        source = rule.get("source", {})
        for row in source.get("rows", [source.get("row")]):
            rows.setdefault((source.get("sheet"), row), []).append(rule["id"])
    mapped = {}
    for name, mapping in (profile or {}).get("mappings", {}).items():
        mapped.setdefault(mapping.get("field_key"), []).append({"mapping": name, "status": mapping.get("status")})
    from .requirements import compile_requirements
    contract = compile_requirements(catalog)
    containers = {(r['parent'], r['child']) for r in contract['containers']}
    implemented = {f['field_key']: f for f in contract['fields']}
    records = []
    for field in catalog["fields"]:
        checks = rows.get((field["source"]["sheet"], field["source"]["row"]), [])
        records.append({"field_key": field["key"], "uid": field["uid"], "term": field["term"],
                        "conditionality": field["conditionality"], "source": field["source"],
                        "mappings": mapped.get(field["key"], []), "cited_by_rules": checks,
                        "business_coverage": "field_contract_implemented",
                        "requirements": {k: v for k, v in implemented[field['key']].items()
                            if k in ('presence','collection_trigger','format','format_basis','enums','scope','select','severity','unused','prohibited','source_note','path_basis')},
                        "needs_applicability_review": field["conditionality"] in ("R", "C")})
    return {"coverage_format": 1, "catalog_id": catalog["catalog_id"], "field_count": len(records),
            "implemented_rule_count": len(ruleset["rules"])+len(contract['fields'])+len(containers),
            "legacy_rule_count": len(ruleset['rules']), "field_requirement_count": len(contract['fields']),
            "container_requirement_count": len(containers), "container_source_row_count": len(contract['containers']),
            "policy_version": contract['policy_version'], "submission_ready": False,
            "fields": records, "unimplemented": ruleset["unimplemented"],
            "limitations": ["Field contracts check presence, formats and active business enums; counts are not an acceptance percentage.",
                "The contract count excludes additional cross-field/relationship checks and does not count runtime instances.",
                "External facts require a reviewed basis per XML scope. Unknown facts require review; no completeness percentage is inferred."]}
