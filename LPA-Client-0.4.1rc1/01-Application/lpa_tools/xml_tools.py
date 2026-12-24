"""Local XSD validation and an explicitly limited, reviewed rule set."""
from collections import Counter
from pathlib import Path
from urllib.parse import unquote, urlparse

from lxml import etree

from .catalog import check_catalog, schema_manifest
from .common import LPAError, read_json, digest

NS = {"mismo": "http://www.mismo.org/residential/2009/schemas",
      "request": "http://www.freddiemac.com/lpa/LPALoanAssessmentService/schemas",
      "lpa": "http://www.datamodelextension.org/Schema/LPA",
      "ulad": "http://www.datamodelextension.org/Schema/ULAD",
      "xlink": "http://www.w3.org/1999/xlink"}


def qname(name, attribute=False):
    if ":" in name:
        prefix, local = name.split(":", 1)
        if prefix not in NS:
            raise LPAError(f"Unknown namespace prefix: {prefix}")
        return f"{{{NS[prefix]}}}{local}"
    return name if attribute else f"{{{NS['mismo']}}}{name}"


def secure_parse(data):
    if len(data) > 20 * 1024 * 1024:
        raise LPAError("XML exceeds the 20 MiB input limit")
    parser = etree.XMLParser(resolve_entities=False, load_dtd=False, no_network=True,
                             huge_tree=False, remove_comments=True)
    try:
        root = etree.fromstring(data, parser)
    except etree.XMLSyntaxError as error:
        raise LPAError(f"Malformed XML at line {error.lineno}; contents omitted") from None
    if root.getroottree().docinfo.doctype:
        raise LPAError("DTD declarations are not supported")
    return root


class LocalSchemas(etree.Resolver):
    def __init__(self, root):
        self.root = Path(root).resolve()

    def resolve(self, url, pubid, context):
        parsed = urlparse(url)
        windows_path = len(parsed.scheme) == 1 and len(url) > 2 and url[1] == ":" and url[2] in ("/", "\\")
        if (parsed.scheme not in ("", "file") and not windows_path) or parsed.netloc:
            raise LPAError("Only local schema imports are supported")
        raw_path = url if windows_path else unquote(parsed.path)
        if parsed.scheme == "file" and len(raw_path) > 2 and raw_path[0] == "/" and raw_path[2] == ":":
            raw_path = raw_path[1:]
        path = Path(raw_path).resolve()
        if not path.is_relative_to(self.root):
            raise LPAError("Schema import escapes the supplied schema directory")
        return self.resolve_filename(str(path), context)


def compile_schema(schema_root, entry, catalog=None):
    root = Path(schema_root).resolve()
    path = (root / entry).resolve()
    if not path.is_relative_to(root):
        raise LPAError("Schema entry must be inside schema_root")
    if catalog is not None:
        check_catalog(catalog)
        if schema_manifest(root) != catalog["source"]["schemas"]:
            raise LPAError("Schema sources differ from the catalog; rebuild and review changes")
    parser = etree.XMLParser(resolve_entities=False, load_dtd=False, no_network=True)
    parser.resolvers.add(LocalSchemas(root))
    try:
        doc = etree.parse(str(path), parser)
        if doc.docinfo.doctype:
            raise LPAError("DTD declarations are not supported in schemas")
        return etree.XMLSchema(doc)
    except etree.LxmlError:
        raise LPAError("Schema compilation failed; check schema syntax and confined local imports") from None


def compile_response_schema(schema_root, manifest_path, expected_id):
    manifest = read_json(manifest_path)
    if manifest.get("manifest_format") != 1 or digest(manifest) != expected_id:
        raise LPAError("Response schema manifest differs from the reviewed configuration")
    if schema_manifest(schema_root) != manifest["schemas"]:
        raise LPAError("Response schema sources differ from the reviewed manifest")
    return compile_schema(schema_root, manifest["entry"])


def relationship_issues(root):
    issues = []
    label_key = qname("xlink:label", True)
    for container in root.iter(qname("RELATIONSHIPS")):
        scope = container.getparent()
        labels = [n.get(label_key) for n in scope.iter() if n.get(label_key)]
        counts = Counter(labels)
        if any(count > 1 for count in counts.values()):
            issues.append({"code": "duplicate_xlink_label", "path": root.getroottree().getpath(scope)})
        for relation in container.findall(qname("RELATIONSHIP")):
            path = root.getroottree().getpath(relation)
            for attr in ("xlink:from", "xlink:to"):
                value = relation.get(qname(attr, True))
                if not value or counts[value] != 1:
                    issues.append({"code": "unresolved_xlink_endpoint", "path": path, "attribute": attr})
            if not relation.get(qname("xlink:arcrole", True)):
                issues.append({"code": "missing_xlink_arcrole", "path": path})
    return issues


def asset_ownership_issues(root):
    issues = []
    arc = "urn:fdc:mismo.org:2009:residential/ASSET_IsAssociatedWith_ROLE"
    for deal in root.xpath("//mismo:DEAL", namespaces=NS):
        borrowers = deal.xpath("mismo:PARTIES/mismo:PARTY/mismo:ROLES/mismo:ROLE"
                               "[mismo:ROLE_DETAIL/mismo:PartyRoleType='Borrower']", namespaces=NS)
        assets = deal.xpath("mismo:ASSETS/mismo:ASSET", namespaces=NS)
        eligible = [a for a in assets if a.findtext("mismo:ASSET_DETAIL/mismo:AssetType", namespaces=NS)
                    not in ("RealEstateOwned", "GiftOfCash", "GiftOfEquity", "GiftOfPropertyEquity", "Grant")]
        labels = {n.get(qname("xlink:label", True)): n for n in deal.iter()
                  if n.get(qname("xlink:label", True))}
        covered = set()
        for relation in deal.xpath("mismo:RELATIONSHIPS/mismo:RELATIONSHIP", namespaces=NS):
            if relation.get(qname("xlink:arcrole", True)) != arc:
                continue
            source = labels.get(relation.get(qname("xlink:from", True)))
            target = labels.get(relation.get(qname("xlink:to", True)))
            if source not in eligible or target not in borrowers:
                issues.append({"code": "asset_relationship_requires_eligible_asset_and_borrower_role",
                               "path": root.getroottree().getpath(relation)})
            else:
                covered.add(source)
        if len(borrowers) > 1:
            for asset in eligible:
                if asset not in covered:
                    issues.append({"code": "asset_owner_relationship_missing",
                                   "path": root.getroottree().getpath(asset)})
    return issues


def evaluate_rules(root, ruleset, catalog):
    if ruleset.get("ruleset_format") != 1 or not ruleset.get("rules"):
        raise LPAError("A supported, nonempty reviewed ruleset is required")
    if ruleset.get("catalog_id") != catalog["catalog_id"]:
        raise LPAError("Business rules have not been reviewed for this catalog fingerprint")
    results = []
    for rule in ruleset["rules"]:
        issues, evaluated = [], 0
        if rule["kind"] == "xlink_integrity":
            evaluated = len(list(root.iter(qname("RELATIONSHIP"))))
            issues = relationship_issues(root)
        elif rule["kind"] == "asset_ownership":
            evaluated = len(root.xpath("//mismo:ASSET", namespaces=NS))
            issues = asset_ownership_issues(root)
        elif rule["kind"] == "assertion":
            for node in root.xpath(rule["selector"], namespaces=NS):
                evaluated += 1
                if not bool(node.xpath(rule["test"], namespaces=NS)):
                    issues.append({"code": rule["code"], "path": root.getroottree().getpath(node)})
        elif rule["kind"] == "occurs":
            for node in root.xpath(rule["selector"], namespaces=NS):
                evaluated += 1
                count = len(node.xpath(rule["children"], namespaces=NS))
                if not rule["min"] <= count <= rule["max"]:
                    issues.append({"code": "container_cardinality", "path": root.getroottree().getpath(node),
                                   "min": rule["min"], "max": rule["max"], "observed": count})
        elif rule["kind"] == "sequence_uniqueness":
            for parent in root.iter():
                seen = set()
                for node in parent:
                    if (isinstance(node.tag, str) and node.tag.startswith("{" + NS['mismo'] + "}")
                            and node.get("SequenceNumber") is not None):
                        evaluated += 1
                        try:
                            key = (node.tag, int(node.get("SequenceNumber")))
                        except ValueError:
                            issues.append({"code": "invalid_sequence_number", "path": root.getroottree().getpath(node)})
                            continue
                        if key in seen:
                            issues.append({"code": "duplicate_sibling_sequence_number",
                                           "path": root.getroottree().getpath(node)})
                        seen.add(key)
        elif rule["kind"] == "values":
            nodes = root.xpath(rule["selector"], namespaces=NS)
            if len(nodes) < rule.get("min_occurs", 0):
                issues.append({"code": "missing_required_node", "selector": rule["selector"]})
            for node in nodes:
                if "when" in rule:
                    actual = node.xpath(rule["when"]["selector"], namespaces=NS)
                    if not actual or str(actual[0]) != rule["when"]["equals"]:
                        continue
                evaluated += 1
                values = node.xpath(rule["value_selector"], namespaces=NS)
                path = root.getroottree().getpath(node)
                if not values or any(str(v).strip() not in rule["allowed"] for v in values):
                    issues.append({"code": "required_or_allowed_value", "path": path,
                                   "allowed": rule["allowed"]})
        else:
            raise LPAError("Unsupported business rule kind")
        results.append({"id": rule["id"], "source": rule["source"], "evaluated": evaluated,
                        "status": "fail" if issues else "pass" if evaluated else "not_applicable",
                        "issues": issues})
    return {"status": "fail" if any(r["status"] == "fail" for r in results) else "pass",
            "coverage": "core_rules_only; see requirements for all field contracts", "ruleset_version": ruleset["version"], "rules": results,
            "unimplemented": ruleset["unimplemented"]}


def validate_request(data, schema, catalog, ruleset=None, context=None, requirements=None):
    check_catalog(catalog)
    base = {"report_format": 1, "catalog_id": catalog["catalog_id"],
            "ruleset_sha256": digest(ruleset) if ruleset else None,
            "submission_ready": False,
            "readiness_reason": "Local request requirements are checked; external context and service acceptance require separate evidence."}
    try:
        root = secure_parse(data)
    except LPAError as error:
        return {**base, "status": "fail", "xml": {"status": "fail", "error": str(error)},
                "schema": {"status": "not_run"}, "business": {"status": "not_run"}}
    if root.tag != qname("request:LPALoanAssessmentServiceRequest"):
        schema_ok = False
        diagnostics = [{"code": "unexpected_request_root", "line": 1, "path": "/"}]
    else:
        schema_ok = schema.validate(root)
        # libxml2 messages can contain borrower values. Keep codes and locations only.
        diagnostics = [{"code": e.type_name, "line": e.line, "path": e.path} for e in schema.error_log]
    business = evaluate_rules(root, ruleset, catalog) if ruleset and schema_ok else {
        "status": "not_run" if not schema_ok else "not_available", "coverage": "none"}
    from .requirements import evaluate_requirements
    comprehensive = evaluate_requirements(root, catalog, context, requirements) if schema_ok and ruleset else {"status":"not_run"}
    if comprehensive['status'] == 'fail': business['status'] = 'fail'
    status = ("fail" if not schema_ok or business["status"] == "fail" else
              "review_required" if comprehensive['status'] == 'review_required' else
              "local_checks_passed" if business["status"] == "pass" else "incomplete")
    return {**base, "status": status, "xml": {"status": "pass"},
            "schema": {"status": "pass" if schema_ok else "fail", "issues": diagnostics},
            "business": business, "requirements": comprehensive}


def inspect_response(data, include_values=False):
    root = secure_parse(data)
    tree = root.getroottree()
    records = []
    for node in root.iter():
        if not isinstance(node.tag, str):
            continue
        record = {"path": tree.getpath(node), "name": node.tag,
                  "attributes": dict(node.attrib) if include_values else sorted(node.attrib),
                  "child_count": len(node)}
        if include_values and node.text and node.text.strip():
            record["text"] = node.text.strip()
        records.append(record)
    return {"response_inspection_format": 1, "schema_status": "unavailable",
            "reason": "This command only inventories XML. Use response-analyze for configured schema checks.",
            "interpretation": "Structural inspection only; no success/failure or feedback-code interpretation.",
            "values_included": include_values, "nodes": records}
