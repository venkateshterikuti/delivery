"""Reconcile reviewed workbook field contracts with the local request XSD pack."""
from collections import defaultdict
from pathlib import Path

from lxml import etree

from .common import LPAError
from .xml_tools import NS as PREFIXES

XSD_NS = "http://www.w3.org/2001/XMLSchema"
NS = {"xsd": XSD_NS}


def _qualified(value, default_namespace):
    if ":" not in value:
        return default_namespace, value
    prefix, local = value.split(":", 1)
    return PREFIXES.get(prefix), local


def _schema_declarations(schema_root):
    declarations = defaultdict(list)
    groups = defaultdict(list)
    root = Path(schema_root).resolve()
    files = sorted(root.rglob("*.xsd"))
    if not files:
        raise LPAError("No XSD sources found")
    complex_groups = defaultdict(list)
    for path in files:
        parser = etree.XMLParser(no_network=True, resolve_entities=False, load_dtd=False)
        schema = etree.parse(str(path), parser).getroot()
        target_namespace = schema.get("targetNamespace")
        for complex_type in schema.xpath(".//xsd:complexType[@name]", namespaces=NS):
            complex_groups[(target_namespace, complex_type.get("name"))].extend(
                complex_type.xpath(".//xsd:attributeGroup/@ref", namespaces=NS))
        for group in schema.xpath(".//xsd:attributeGroup[@name]", namespaces=NS):
            group_key = (target_namespace, group.get("name"))
            groups[group_key].extend(group.xpath("./xsd:attribute/@ref|./xsd:attribute/@name", namespaces=NS))
        for node in schema.xpath(".//*[self::xsd:element or self::xsd:attribute]", namespaces=NS):
            name, ref = node.get("name"), node.get("ref")
            kind = etree.QName(node).localname
            if name:
                namespace = target_namespace if node.get("form", schema.get("elementFormDefault")) == "qualified" else None
                local = name
            elif ref:
                namespace, local = _qualified(ref, target_namespace)
            else:
                continue
            owners = node.xpath("ancestor::xsd:complexType[1]", namespaces=NS)
            declarations[(kind, namespace, local)].append({
                "kind": kind, "namespace": namespace, "local_name": local,
                "owner": owners[0].get("name") if owners else None,
                "type": node.get("type"), "file": str(path.relative_to(root)),
                "line": node.sourceline, "ref": ref,
            })
    return declarations, groups, complex_groups


def audit_catalog(catalog, schema_root):
    declarations, groups, complex_groups = _schema_declarations(schema_root)
    from .reconciliation import interpretations
    from .catalog import schema_manifest
    alternatives = interpretations(catalog)
    if alternatives and schema_manifest(schema_root) != catalog["source"]["schemas"]:
        alternatives = {}
    findings, resolutions = [], []
    counts = defaultdict(int)
    for field in catalog.get("fields", []):
        term_namespace, term = _qualified(field["term"], PREFIXES["mismo"])
        parent_namespace, parent = _qualified(field.get("parent", ""), PREFIXES["mismo"])
        kind = field.get("kind")
        candidates = declarations.get((kind, term_namespace, term), [])
        matching_parent = [item for item in candidates if item["owner"] == parent]
        group_members = []
        for group_ref in complex_groups.get((parent_namespace, parent), []):
            group_members.extend(groups.get(_qualified(group_ref, parent_namespace), []))
        group_member_keys = {_qualified(member, PREFIXES["xlink"]) for member in group_members}
        if term_namespace == PREFIXES["xlink"] and kind == "attribute" and (term_namespace, term) in group_member_keys:
            status = "pass"
        elif term_namespace == PREFIXES["xlink"] and kind == "attribute" and candidates:
            status = "review_required"
            reason = "XLink attribute is declared globally but the documented parent type does not expose it"
        elif matching_parent:
            status = "pass"
        elif not candidates:
            status = "missing_declaration"
            reason = "No XSD declaration matches catalog term, namespace and kind"
        else:
            status = "parent_mismatch"
            reason = "XSD declaration exists but is not owned by the documented parent type"
        correction = alternatives.get(field.get("key"))
        if correction and status in ("parent_mismatch","missing_declaration"):
            key, value, evidence = correction
            effective = {**field, key:value}
            namespace, local = _qualified(effective["term"], PREFIXES["mismo"])
            owners = [d for d in declarations.get((kind, namespace, local), [])
                      if d["owner"] == effective["parent"]]
            if len(owners) == 1:
                item = owners[0]
                resolutions.append([field["uid"], status, field[key], value, evidence,
                                    item["file"]+" L"+str(item["line"]), field["conditionality"]])
                status = "pass"
        counts[status] += 1
        if status != "pass":
            findings.append({
                "uid": field.get("uid"), "term": field.get("term"), "kind": kind,
                "documented_parent": field.get("parent"), "status": status, "reason": reason,
                "declarations": candidates, "source": field.get("source"),
            })
    return {
        "audit_format": 2, "resolutions": resolutions, "direct_matches": counts["pass"]-len(resolutions), "status": "pass" if not findings else "review_required",
        "catalog_fields": len(catalog.get("fields", [])), "pass_count": counts["pass"],
        "finding_count": len(findings), "counts": dict(sorted(counts.items())), "findings": findings,
        "scope": "Offline reconciliation of catalog field contracts against the supplied local XSD pack.",
    }
