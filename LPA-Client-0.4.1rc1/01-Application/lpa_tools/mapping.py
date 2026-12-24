"""Reviewed mappings and an ordered, declarative XML template. No eval/code execution."""
from copy import deepcopy
import math
import re
from decimal import Decimal, InvalidOperation

from lxml import etree

from .applicants import MAX_BORROWERS, bind_graph, check_graph, verify_graph
from .catalog import check_catalog
from .common import LPAError
from .xml_tools import NS, qname

MISSING = object()

SERIALIZE_NSMAP = {None: NS["mismo"], "lparqst": NS["request"],
                   "lpa": NS["lpa"], "ulad": NS["ulad"], "xlink": NS["xlink"]}


def resolve(pointer, root, current):
    if not isinstance(pointer, str) or not re.fullmatch(r"[$@](?:/.*)?", pointer):
        raise LPAError("Source pointer must begin with $ or @ followed by JSON Pointer segments")
    value = root if pointer[0] == "$" else current
    for raw in pointer[2:].split("/") if len(pointer) > 1 else []:
        if re.search(r"~(?![01])", raw):
            raise LPAError("Invalid JSON Pointer escape")
        key = raw.replace("~1", "/").replace("~0", "~")
        if isinstance(value, dict):
            value = value.get(key, MISSING)
        elif isinstance(value, list) and re.fullmatch(r"0|[1-9][0-9]*", key):
            index = int(key)
            value = value[index] if index < len(value) else MISSING
        else:
            return MISSING
    return value


def scalar(value, transform="identity", enum_map=None):
    if value is None or value is MISSING or isinstance(value, (dict, list)):
        raise LPAError("Mapping requires a non-null scalar value")
    if isinstance(value, float) and not math.isfinite(value):
        raise LPAError("Non-finite mapping value")
    if transform == "enum":
        key = str(value).lower() if isinstance(value, bool) else str(value)
        if not isinstance(enum_map, dict) or key not in enum_map:
            raise LPAError("Source value has no reviewed enum mapping")
        return scalar(enum_map[key])
    if transform == "decimal2":
        try:
            number = Decimal(str(value))
            if not number.is_finite() or number != number.quantize(Decimal("0.01")):
                raise LPAError("decimal2 rejects precision loss; specify upstream rounding explicitly")
            return format(number, ".2f")
        except InvalidOperation:
            raise LPAError("decimal2 requires a finite decimal value") from None
    if transform != "identity":
        raise LPAError("Unsupported transform")
    return str(value).lower() if isinstance(value, bool) else str(value)


def init_profile(client_id, catalog):
    check_catalog(catalog)
    return {"profile_format": 1, "client_id": client_id,
            "catalog_id": catalog["catalog_id"], "scope": {"status": "unreviewed"},
            "structural_review": {"status": "unreviewed", "reason": ""},
            "mappings": {}, "template": None,
            "decisions": [], "unresolved": ["Confirm product scope, mappings and ordered XML template."]}


def check_profile(profile, catalog):
    check_catalog(catalog)
    if profile.get("profile_format") != 1 or not profile.get("client_id"):
        raise LPAError("Profile format 1 and client_id are required")
    if profile.get("catalog_id") != catalog["catalog_id"]:
        raise LPAError("Profile catalog fingerprint is stale; run upgrade comparison and review mappings")
    if profile.get("scope", {}).get("status") != "confirmed" or profile.get("unresolved"):
        raise LPAError("Profile scope or unresolved decisions require review")
    if not profile.get("template"):
        raise LPAError("Profile needs an ordered XML template")
    fields = {f["key"]: f for f in catalog["fields"]}
    mappings = profile.get("mappings", {})
    for name, mapping in mappings.items():
        if mapping.get("status") != "confirmed" or not mapping.get("reason"):
            raise LPAError(f"Mapping {name} needs confirmation and a semantic rationale")
        if mapping.get("field_key") not in fields:
            raise LPAError(f"Mapping {name} references an unknown catalog field")
        if fields[mapping["field_key"]].get("conditionality") == "N/A":
            raise LPAError("Unused catalog field cannot be mapped")
        if ("source" in mapping) == ("constant" in mapping):
            raise LPAError(f"Mapping {name} needs exactly one source or constant")
        if "source" in mapping:
            resolve(mapping["source"], {}, {})
        if "override_source" in mapping:
            resolve(mapping["override_source"], {}, {})
        if mapping.get("on_missing", "error") not in ("error", "omit"):
            raise LPAError(f"Mapping {name} has an unsupported missing-value policy")
        from .conversions import CUSTOM, arguments
        transform = mapping.get("transform","identity")
        if transform in tuple(CUSTOM):
            arguments(mapping)
            fmt = fields[mapping["field_key"]]["format"].split()[0]
            if fmt != ("Date" if transform=="date_iso" else "Amount") or not profile.get("generation"):
                raise LPAError("Conversion needs a matching catalog type and reviewed generated binding")
        if transform not in ("identity", "decimal2", "enum","amount_ratio","date_iso"):
            raise LPAError(f"Mapping {name} has an unsupported transform")
        if "constant" in mapping and profile.get("synthetic") is not True:
            raise LPAError(f"Client mapping {name} must read an application source")
    if "application_graph" in profile:
        check_graph(profile["application_graph"], resolve)
    used = set()

    def binding(spec, path, attr=None, local=False):
        if not isinstance(spec, dict):
            raise LPAError("Template values must be explicit binding objects")
        if "mapping" in spec:
            if set(spec) != {"mapping"} or spec["mapping"] not in mappings:
                raise LPAError("Invalid mapping binding")
            name = spec["mapping"]
            field = fields[mappings[name]["field_key"]]
            from .requirements import selectors
            target = tuple(qname(p) for p in selectors(field)['parts'])
            if field["kind"] == "attribute":
                matches = attr and target == path and qname(field["term"], True) == qname(attr, True)
            else:
                matches = not attr and target + (qname(field["term"]),) == path
            if not matches:
                raise LPAError(f"Mapping {name} is bound to the wrong XML context")
            if local:
                for source in ("source", "override_source"):
                    pointer = mappings[name].get(source, "@")
                    if not pointer.startswith("@") or re.search(r"/[0-9]+(?:/|$)", pointer):
                        raise LPAError(f"Mapping {name} must use the current application record")
            used.add(name)
        else:
            review = profile.get("structural_review", {})
            if not attr or not (attr.startswith("xlink:") or attr == "SequenceNumber"):
                raise LPAError("Data values require catalog mappings; direct bindings are for link attributes only")
            if review.get("status") != "confirmed" or not review.get("reason"):
                raise LPAError("Relationship and sequence bindings require structural review")
            if set(spec) not in ({"source"}, {"constant"}):
                raise LPAError("Structural binding needs exactly one source or constant")
            if "constant" in spec and attr != "xlink:arcrole" and profile.get("synthetic") is not True:
                raise LPAError("Client labels and sequences must be application-derived")
            if "source" in spec:
                resolve(spec["source"], {}, {})

    def visit(node, parent=(), local=False):
        if not isinstance(node, dict) or set(node) - {"tag", "repeat", "text", "attributes", "children", "omit_empty"}:
            raise LPAError("Unsupported XML template node")
        if "tag" not in node:
            raise LPAError("Template node needs a tag")
        if "omit_empty" in node and (node["omit_empty"] is not True or not node.get("children") or not parent):
            raise LPAError("omit_empty is only supported on optional containers")
        path = parent + (qname(node["tag"]),)
        if "repeat" in node:
            resolve(node["repeat"], {}, {})
            graph = profile.get("application_graph")
            if graph:
                if local and not node["repeat"].startswith("@"):
                    raise LPAError("Nested application collections must use the current record")
                local = local or node["repeat"] in (graph["borrowers"], graph.get("organizations")) or any(
                    node["repeat"] == group["source"] for group in graph["ownership"])
        if "text" in node:
            if node.get("children"):
                raise LPAError("Scalar template nodes cannot have children")
            binding(node["text"], path, local=local)
        for attr, spec in node.get("attributes", {}).items():
            binding(spec, path, attr, local)
        for child in node.get("children", []):
            visit(child, path, local)

    if qname(profile["template"]["tag"]) != qname("MESSAGE") or "repeat" in profile["template"]:
        raise LPAError("Template must have one MISMO MESSAGE root")
    visit(profile["template"])
    if set(mappings) - used:
        raise LPAError("Profile contains unused mappings; bind or remove them explicitly")
    return {"status": "pass", "client_id": profile["client_id"], "catalog_id": catalog["catalog_id"],
            "confirmed_mappings": len(used), "business_completeness": "not_evaluated"}


def render_request(data, profile, catalog):
    check_profile(profile, catalog)

    if not isinstance(data, dict):
        raise LPAError("Expected an application object")
    from .approval import require_approval
    require_approval(profile, data)
    graph = profile.get("application_graph")
    if graph:
        data = deepcopy(data)
        labels = bind_graph(data, graph, resolve, MISSING)

    def value(spec, current):
        mapping = profile["mappings"][spec["mapping"]] if "mapping" in spec else spec
        raw = MISSING
        if "override_source" in mapping:
            raw = resolve(mapping["override_source"], data, current)
        if raw is MISSING:
            raw = resolve(mapping["source"], data, current) if "source" in mapping else mapping["constant"]
        if raw is MISSING and mapping.get("on_missing") == "omit":
            return MISSING
        from .conversions import CUSTOM, convert
        if mapping.get("transform") in CUSTOM:
            prefix = mapping["source"].rsplit("/",1)[0]
            return convert(raw,mapping,resolve(prefix,data,current))
        return scalar(raw, mapping.get("transform", "identity"), mapping.get("enum_map"))

    def emit(node, parent, current):
        contexts = [current]
        if "repeat" in node:
            contexts = resolve(node["repeat"], data, current)
            if contexts is MISSING and "__lpa" not in data and node["repeat"] in ("$/__lpa/lpa", "$/__lpa/aus"):
                contexts = []  # Initial request has no stored resubmission identifiers.
            if not isinstance(contexts, list):
                raise LPAError("Repeated template nodes require an array, including when empty")
        for context in contexts:
            text = value(node["text"], context) if "text" in node else None
            if text is MISSING:
                continue
            element = etree.SubElement(parent, qname(node["tag"]))
            element.text = text
            for attr, spec in node.get("attributes", {}).items():
                result = value(spec, context)
                if result is not MISSING:
                    element.set(qname(attr, True), result)
            for child in node.get("children", []):
                emit(child, element, context)
            if node.get("omit_empty") and not len(element):
                parent.remove(element)

    envelope = etree.Element(qname("request:LPALoanAssessmentServiceRequest"), nsmap=SERIALIZE_NSMAP)
    emit(profile["template"], envelope, data)
    for deal in envelope.iter(qname("DEAL")):
        borrowers = deal.xpath("mismo:PARTIES/mismo:PARTY/mismo:ROLES/mismo:ROLE"
                               "[mismo:ROLE_DETAIL/mismo:PartyRoleType='Borrower']", namespaces=NS)
        if not 1 <= len(borrowers) <= MAX_BORROWERS:
            raise LPAError(f"Expected between 1 and {MAX_BORROWERS} borrowers")
    if graph:
        verify_graph(envelope, labels, data["__relationships"])
    return etree.tostring(envelope, xml_declaration=True, encoding="UTF-8", pretty_print=True)
