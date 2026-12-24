"""Compare source catalogs without approving client migrations automatically."""
from .catalog import check_catalog
from .common import LPAError


def enum_evidence(catalog):
    grouped = {}
    for row in catalog["reference_tables"]["8-Supported Enums"]:
        cells = row["cells"]
        uid = cells.get("A", {}).get("text", "")
        if not uid or not uid[0].isdigit():
            continue
        grouped.setdefault(uid, []).append({k: v for k, v in cells.items()})
    return grouped


def compare_catalogs(baseline, target, profile=None):
    check_catalog(baseline)
    check_catalog(target)
    if profile and profile.get("catalog_id") != baseline["catalog_id"]:
        raise LPAError("Upgrade profile must be pinned to the baseline catalog")
    old = {f["key"]: f for f in baseline["fields"]}
    new = {f["key"]: f for f in target["fields"]}
    mapped = {}
    for name, item in (profile or {}).get("mappings", {}).items():
        mapped.setdefault(item["field_key"], []).append(name)
    changes = []
    ignored = {"source", "sort_id", "kind_basis"}
    for key in sorted(old.keys() | new.keys()):
        before, after = old.get(key), new.get(key)
        properties = sorted(k for k in (before or {}).keys() | (after or {}).keys()
                            if k not in ignored and (before or {}).get(k) != (after or {}).get(k))
        if not properties:
            continue
        field = after or before
        changes.append({"field_key": key, "uid": field["uid"], "term": field["term"],
                        "kind": "added" if before is None else "removed" if after is None else "changed",
                        "properties": properties, "affected_mappings": mapped.get(key, []),
                        "property_changes": {p: {"before": (before or {}).get(p), "after": (after or {}).get(p)}
                                             for p in properties},
                        "source_before": before["source"] if before else None,
                        "source_after": after["source"] if after else None,
                        "review_even_if_unmapped": bool(after and after.get("conditionality") in ("R", "C"))})
    schema_change = baseline["source"]["schemas"] != target["source"]["schemas"]
    table_change = baseline["reference_tables"] != target["reference_tables"]
    evidence_change = baseline["source_rows"] != target["source_rows"]
    before_enums, after_enums = enum_evidence(baseline), enum_evidence(target)
    reference_changes = []
    for uid in sorted(before_enums.keys() | after_enums.keys()):
        if before_enums.get(uid) != after_enums.get(uid):
            affected = sorted({name for field in list(old.values()) + list(new.values())
                               if field["uid"] == uid for name in mapped.get(field["key"], [])})
            reference_changes.append({"sheet": "8-Supported Enums", "uid": uid,
                                      "affected_mappings": affected})
    affected_names = {m for change in changes + reference_changes for m in change["affected_mappings"]}
    changed = baseline["catalog_id"] != target["catalog_id"]
    return {"upgrade_report_format": 1, "baseline_catalog_id": baseline["catalog_id"],
            "target_catalog_id": target["catalog_id"], "changes": changes,
            "reference_changes": reference_changes,
            "affected_mappings": sorted(affected_names),
            "code_locations_to_review": {name: (profile or {}).get("mappings", {}).get(name, {}).get("code_locations", [])
                                         for name in sorted(affected_names)},
            "schema_review_required": schema_change,
            "reference_table_review_required": table_change,
            "workbook_evidence_changed": evidence_change,
            "status": "review_required" if changed else "identical_catalog",
            "limitations": ["No mapping impact does not establish release compatibility.",
                            "Container cardinality, formatting, source corrections and unmapped conditional requirements need review.",
                            "This report does not modify profiles or approve a migration."]}
