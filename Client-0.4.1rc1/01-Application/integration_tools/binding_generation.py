"""Compile client-selected catalog keys into a scoped request template, without sample literals."""
from collections import Counter, defaultdict
from copy import deepcopy
from .applicants import OWNER_TYPES, bind_graph, check_graph
from .approval import internal_sources
from .assistance import tokens, context_tokens
from .common import LPAError
from .mapping import init_profile, resolve, MISSING
from .requirements import selectors
from .requirements_policy import IDENTIFIERS


def draft_candidate(row):
    return bool(row["candidates"] and not row["draft_blocker"]
                and row["candidates"][0]["confidence_tier"] == "high")


def unique(items):
    choices = list(items)
    return choices[0] if len(choices) == 1 else None


def infer_graph(suggestions):
    """Vote using catalog ancestry, then require one compatible set of relationship pointers."""
    paths = suggestions["shape"]
    scopes = defaultdict(Counter)
    for row in suggestions["fields"]:
        path = row["path"]
        if "/*/" not in path or not row["candidates"]:
            continue
        parent = path.rsplit("/*/", 1)[0]
        top = row["candidates"][0]
        # A foreign-key name often contains the *other* table's role.
        if tokens(path.split("/")[-1]) & {"id", "key", "ids", "keys"} or top["evidence"]["type"] == 0:
            continue
        parts = top["xpath"].split("/")
        for tag in ("EMPLOYER", "CURRENT_INCOME_ITEM", *sorted(OWNER_TYPES), "PARTY"):
            if any(segment.split("[")[0] == tag for segment in parts):
                scopes[parent][tag] += 1 + bool(context_tokens(parent.split("/")[-1]) & context_tokens(tag))
                break
    def collection(tag, parent="$"):
        choices = []
        for path, votes in scopes.items():
            if not path.startswith(parent + "/") or "/*" in path[len(parent):]:
                continue
            # Nested jobs and earnings can only compete with other nested record types.
            peers = {"EMPLOYER", "CURRENT_INCOME_ITEM"} if "/*" in parent else OWNER_TYPES | {"PARTY"}
            if votes[tag] and votes[tag] > max((votes[k] for k in peers - {tag}), default=0):
                choices.append(path)
        return unique(choices)
    def pointer(parent, predicate):
        prefix = parent + "/*/"
        return unique("@/" + path[len(prefix):] for path, kinds in paths.items()
                      if path.startswith(prefix) and "/" not in path[len(prefix):]
                      and predicate(tokens(path[len(prefix):]), kinds))
    def identity(words, kinds):
        return words in ({"key"}, {"id"}, {"identifier"}) and set(kinds) <= {"string", "integer"}

    # Only a unique collection with both exact fields can be proposed independently
    # of borrowers. Aliases and competing lists need an explicit reviewed graph.
    pairs = defaultdict(set)
    for path in paths:
        if path.count("/*/") == 1:
            parent, key = path.split("/*/")
            if "/" not in key:
                pairs[parent].add(frozenset(tokens(key)))
    orgs = unique(p for p, fields in pairs.items()
                  if all(frozenset(tokens(t)) in fields for t in ("PartyRoleType", "PartyRoleIdentifier")))
    if orgs:
        scopes.pop(orgs, None)
    people = collection("PARTY")
    if not people:
        return None
    jobs = collection("EMPLOYER", people + "/*")
    pay = collection("CURRENT_INCOME_ITEM", people + "/*")
    if not jobs or not pay:
        return None
    graph = {"borrowers": people, "borrower_id": pointer(people, identity),
             "employers": "@" + jobs[len(people)+2:], "incomes": "@" + pay[len(people)+2:],
             "employer_id": pointer(jobs, identity),
             "income_employer_id": pointer(pay, lambda w, k: w & {"id", "key", "identifier"}
                                           and set(k) <= {"null", "string", "integer"}),
             "employment_indicator": pointer(pay, lambda w, k: k == ["boolean"]),
             "ownership": []}
    if orgs:
        graph["organizations"] = orgs
    for kind in sorted(OWNER_TYPES):
        source = collection(kind)
        if source:
            graph["ownership"].append({"type": kind, "source": source,
                                       "owners": pointer(source, lambda w, k: k == ["array"])})
    try:
        check_graph(graph, resolve)
    except LPAError:
        return None
    return graph


def binding_options(data, suggestions, supplied):
    allowed = {"form_fields", "glossary", "application_graph", "scope_description", "lifecycle_sources", "transforms", "validation_context"}
    if not isinstance(supplied, dict) or set(supplied) - allowed:
        raise LPAError("Unsupported binding options. Check form fields, glossary, graph, scope, lifecycle, transforms and validation context.")
    options = dict(supplied)
    paths = {r["path"] for r in suggestions["fields"]}
    from .semantics import validate
    validate(options.get("glossary",{}), paths)
    lifecycle = {}
    for role in ("application_id", "submission_id", "resubmission"):
        match = unique(path for path in paths if "/*" not in path and tokens(path.split("/")[-1]) == tokens(role))
        if match:
            lifecycle[role] = match
    options.setdefault("lifecycle_sources", lifecycle)
    if (not isinstance(options["lifecycle_sources"], dict)
            or not all(isinstance(v, str) and v in paths and "*" not in v.split("/")
                       for v in options["lifecycle_sources"].values())):
        raise LPAError("Lifecycle fields must come from the application sample")
    transforms = options.setdefault("transforms", {})
    if not isinstance(transforms, dict) or not set(transforms) <= paths:
        raise LPAError("Each transform must identify an observed application path")
    from .conversions import arguments, inputs
    for rule in transforms.values():
        if not isinstance(rule, dict) or set(rule) - {"transform", "enum_map", "on_missing","layout","ratio","add_when","basis"}:
            raise LPAError("Generated bindings allow explicit transforms only, never constants")
        if rule.get("transform", "identity") not in ("identity", "decimal2", "enum","date_iso","amount_ratio"):
            raise LPAError("Unsupported transform")
        arguments(rule)
        if rule.get("transform") == "enum" and not isinstance(rule.get("enum_map"), dict):
            raise LPAError("Supply the client code translation table for this enum")
        if "enum_map" in rule and rule.get("transform") != "enum":
            raise LPAError("Only an enum transformation can specify enum_map")
        if rule.get("transform") == "enum" and (not rule["enum_map"] or not all(
                isinstance(v, str) and v.strip() for v in rule["enum_map"].values())):
            raise LPAError("Provide nonempty catalog codes for every enum translation")
        if rule.get("on_missing", "error") not in ("error", "omit"):
            raise LPAError("Use error or omit for on_missing")
    if not set(inputs(transforms)) <= (paths-transforms.keys()):
        raise LPAError("Calculation operands must be separate observed sibling fields")
    if not isinstance(options.setdefault("scope_description", ""), str):
        raise LPAError("Supply a text scope description")
    if "application_graph" not in options:
        options["application_graph"] = infer_graph(suggestions)
    graph = options["application_graph"]
    if graph:
        check_graph(graph, resolve)
        bind_graph(deepcopy(data), graph, resolve, MISSING)
    from .form_evidence import validate as validate_forms
    validate_forms(options, paths)
    return options


def record_scope(field, graph):
    parts = selectors(field)["parts"]
    if not graph:
        return "$", {}
    if "organizations" in graph and "PARTY" in parts and "DEAL" not in parts:
        source = graph["organizations"]
        return source + "/*", {"PARTY": source}
    for group in graph["ownership"]:
        if group["type"] in parts:
            return group["source"] + "/*", {group["type"]: group["source"]}
    if "DEAL" in parts and "PARTY" in parts:
        repeats = {"PARTY": graph["borrowers"]}
        scope = graph["borrowers"] + "/*"
        for tag, key in (("EMPLOYER", "employers"), ("CURRENT_INCOME_ITEM", "incomes")):
            if tag in parts:
                repeats[tag] = graph[key]
                scope += graph[key][1:] + "/*"
        return scope, repeats
    return "$", {}


def source_pointer(path, field, graph):
    scope, repeats = record_scope(field, graph)
    if not path.startswith(scope + "/") or "*" in path[len(scope):].split("/"):
        raise LPAError("Source collection does not match the selected XML scope at " + path)
    return ("@" if repeats else "$") + path[len(scope):], repeats


def generated_profile(client_id, catalog, suggestions, options, answers=None):
    """Only complete workbook answers may yield a final preview. A preview has no approval."""
    final = answers is not None
    profile = init_profile(client_id, catalog)
    profile["generation"] = options
    graph = options["application_graph"]
    if graph:
        profile["application_graph"] = graph
    profile["lifecycle_sources"] = options["lifecycle_sources"]
    special = internal_sources(options)
    fields = {f["key"]: f for f in catalog["fields"]}
    if final:
        if not graph:
            raise LPAError("Unresolved collection roles. Supply a reviewed application_graph in --binding-options")
        if not options["scope_description"].strip():
            raise LPAError("Provide the client product scope in --binding-options")
        if not special.keys() <= answers.keys():
            raise LPAError("Incomplete graph or lifecycle evidence")
        if any(answers[path]["decision"] != use for path, use in special.items()):
            raise LPAError("Structural and lifecycle references must be reviewed")
        indicator = graph["borrowers"] + "/*" + graph["incomes"][1:] + "/*" + graph["employment_indicator"][1:]
        key = answers.get(indicator, {}).get("field_key")
        if fields.get(key, {}).get("term") != "EmploymentIncomeIndicator":
            raise LPAError("Confirm the employment indicator in the same income record as the job reference")
        if not {"application_id", "submission_id"} <= options["lifecycle_sources"].keys():
            raise LPAError("Supply both client lifecycle pointers")
        profile["scope"] = {"status": "confirmed", "description": options["scope_description"]}
        profile["structural_review"] = {"status": "confirmed", "reason": "Client-selected scoped binding design"}
        profile["unresolved"] = []
        if "validation_context" in options:
            profile["validation_context"] = options["validation_context"]
    else:
        answers = {row["path"]: {"decision": "confirm", "field_key": row["candidates"][0]["field_key"],
                   "reason": row["candidates"][0]["confidence_basis"]} for row in suggestions["fields"]
                   if row["path"] not in special and draft_candidate(row)}
    selected = {}
    for path, item in answers.items():
        if item["decision"] != "confirm":
            continue
        field = fields[item["field_key"]]
        try:
            pointer, repeats = source_pointer(path, field, graph)
        except LPAError:
            if final:
                raise
            continue
        if field["key"] in selected:
            raise LPAError("Multiple sources target the same catalog field. Resolve the conflict explicitly.")
        transform = options["transforms"].get(path, {})
        selected[field["key"]] = (field, repeats, {"source": pointer, "reason": item["reason"], **transform})
    if final:
        if graph.get("organizations"):
            terms = {f["term"] for f, reps, _ in selected.values()
                     if reps.get("PARTY") == graph["organizations"]}
            if not {"PartyRoleType", "PartyRoleIdentifier"} <= terms:
                raise LPAError("Review both organization role and identifier in the same collection")
        if any(answers.get(p, {}).get("decision") != "confirm" for p in options["transforms"]):
            raise LPAError("A configured transformation has no confirmed source")
        # The runtime owns persisted resubmission identifiers. Find their unique catalog contexts.
        for term, slot in (("LoanIdentifier", "lpa"), ("AutomatedUnderwritingCaseIdentifier", "aus")):
            field = unique(f for f in fields.values() if f["term"] == term and
                           (slot != "lpa" or IDENTIFIERS.get(f["uid"]) == "Other"))
            if not field or field["key"] in selected:
                raise LPAError("Cannot identify a unique runtime-managed resubmission slot")
            tag = selectors(field)["parts"][-1]
            selected[field["key"]] = (field, {tag: "$/__lpa/" + slot},
                                      {"source": "@/value", "reason": "Stored runtime identifier on resubmission"})
    profile["template"] = compile_tree(profile, catalog, selected, final)
    return profile


def compile_tree(profile, catalog, selected, final):
    """Use the workbook order, catalog ancestry and reviewed selector contexts."""
    root = {"tag": "MESSAGE"}
    graph = profile.get("application_graph")
    nodes = {(): root}
    links = {"SequenceNumber": {"source": "@/__link/sequence"}, "xlink:label": {"source": "@/__link/label"}}
    marked = {"EMPLOYER", "CURRENT_INCOME_ITEM"}
    if graph:
        marked.update(g["type"] for g in graph["ownership"])
    def parent(field, repeats):
        sel = selectors(field)
        if sel["parts"][0] != root["tag"]:
            raise LPAError("Unsupported request root")
        node, key = root, ()
        for tag, segment in zip(sel["parts"][1:], sel["segments"][1:]):
            if tag == "LOAN" and "RelatedLoan" not in segment:
                segment = tag
            key += (segment,)
            if key not in nodes:
                child = {"tag": tag}
                if tag in repeats:
                    child["repeat"] = repeats[tag]
                if graph and ((tag == "ROLE" and repeats.get("PARTY") == graph["borrowers"]) or (tag in marked and tag in repeats)):
                    child["attributes"] = deepcopy(links)
                nodes[key] = child
                node.setdefault("children", []).append(child)
            node = nodes[key]
            if node.get("repeat") != repeats.get(tag):
                raise LPAError("Conflicting repeat scopes for " + tag)
        return node

    relation = next((f for f in catalog["fields"] if f["term"] == "xlink:from"
                     and f["parent"] == "RELATIONSHIP"), None)
    entries = list(selected.values())
    if graph and relation:
        entries.append((relation, {"RELATIONSHIP": "$/__relationships"}, None))
    for field, repeats, mapping in sorted(entries, key=lambda entry: int(entry[0]["sort_id"])):
        if mapping is None:
            node = parent(field, repeats)
            node["attributes"] = {"SequenceNumber": {"source": "@/sequence"},
                                  **{"xlink:" + name: {"source": "@/" + name} for name in ("arcrole","from","to")}}
            continue
        if IDENTIFIERS.get(field["uid"]) == "Other":
            repeats = {**repeats, "LOAN_IDENTIFIER": "$/__lpa/lpa"}
        node = parent(field, repeats)
        name = "field-" + field["key"]
        profile["mappings"][name] = {"field_key": field["key"], "status": "confirmed" if final else "unreviewed",
                                     **mapping}
        term = field["term"]
        if field["kind"] == "attribute":
            if term in node.get("attributes", {}):
                raise LPAError("Duplicate attribute binding for " + term)
            node.setdefault("attributes", {})[term] = {"mapping": name}
        else:
            if any(c["tag"] == term for c in node.get("children", [])):
                raise LPAError("Duplicate XML binding for " + term)
            node.setdefault("children", []).append({"tag": term, "text": {"mapping": name}})
    def optional(node):
        children = node.get("children", [])
        for child in children:
            optional(child)
        if children and node is not root and not node.get("attributes") and not node.get("repeat") and all(
                c.get("omit_empty") or (c.get("repeat") and not c["repeat"].startswith("$/__lpa")) for c in children):
            node["omit_empty"] = True
    optional(root)
    return root
