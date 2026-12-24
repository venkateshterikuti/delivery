"""Customer review of mapping decisions and unmapped source fields."""
from collections import Counter

from openpyxl import Workbook, load_workbook
from openpyxl.worksheet.datavalidation import DataValidation

from .common import LPAError
from .approval import internal_sources, review_id


def display_source_field_name(path):
    if path.endswith("/*"):
        parent = path[:-2].rsplit("/", 1)[-1]
        return f"{parent}[]" if parent else "collection item[]"
    return path.rsplit("/", 1)[-1] or path


def candidate_label(candidate, candidates):
    same_term = [c for c in candidates if c["term"] == candidate["term"]]
    if len(same_term) <= 1:
        return candidate["term"]
    return f"{candidate['term']} [{candidate['field_key']}]"


def gap_sources(suggestions):
    """Disambiguate repeated field names without changing the gap sheet columns."""
    fields = suggestions["fields"]
    counts = Counter(display_source_field_name(s["path"]) for s in fields)
    result = {}
    for source in fields:
        path = source["path"]
        name = display_source_field_name(path)
        label = name if counts[name] == 1 else path
        if label in result:
            raise LPAError("Duplicate gap source label")
        result[label] = source
    return result


def gap_rows(suggestions, profile):
    rows = []
    paths = scoped_sources(profile)
    for label, source in gap_sources(suggestions).items():
        candidates = source["candidates"]
        best = candidates[0] if candidates else None
        if matching_names(paths, source["path"]):
            continue
        if not candidates:
            reason = "No candidate catalog field shares a name token with this source field."
        elif source.get("draft_blocker"):
            reason = source["draft_blocker"]
        elif len(candidates) > 1 and candidates[1]["confidence_score"] == best["confidence_score"]:
            reason = "Two or more candidates tied for best match; cannot pick one without guessing."
        else:
            reason = f"Best score {best['confidence_score']}. Check threshold and competing source fields."
        rows.append({
            "source_path": source["path"], "source_field_name": label,
            "best_candidate_label": candidate_label(best, candidates) if best else None,
            "best_candidate_field_key": best["field_key"] if best else None,
            "best_candidate_xpath": best["xpath"] if best else None,
            "best_candidate_confidence": best["confidence_score"] if best else None,
            "alternate_candidate_labels": [candidate_label(c, candidates) for c in candidates[1:]],
            "reason_excluded": reason,
        })
    return rows


REVIEW_HEADERS = ["Source field (your data)", "Source path", "Suggested LPA field",
                  "Suggested field key", "Confidence", "Confidence tier", "Other possible matches",
                  "Why review is needed", "Client decision",
                  "Selected LPA field key", "Client notes / reason", "Types", "Application source paths"]


def source_paths_match(mapped_source, discovered_source, *, scope=None, aliases=None):
    """A relative pointer needs client-supplied collection context. Never infer a role by name."""
    if not mapped_source or not discovered_source:
        return False
    if mapped_source.startswith("@/"):
        if not scope or not scope.startswith("$/") or not scope.endswith("/*"):
            return False
        mapped_source = scope + mapped_source[1:]
    return (aliases or {}).get(mapped_source,mapped_source)==discovered_source


def scoped_sources(profile, *, bound_only=False):
    """Expand each relative binding using its own enclosing template repeats."""
    paths = {}

    def absolute(pointer, scope):
        return scope + pointer[1:] if pointer.startswith("@") else pointer

    def visit(node, scope):
        if "repeat" in node:
            scope = absolute(node["repeat"], scope) + "/*"
        for spec in [node.get("text", {}), *node.get("attributes", {}).values()]:
            name = spec.get("mapping")
            mapping = profile.get("mappings", {}).get(name, {})
            for key in ("source", "override_source"):
                if mapping.get(key):
                    paths.setdefault(name, set()).add(absolute(mapping[key], scope))
        for child in node.get("children", []):
            visit(child, scope)

    visit(profile.get("template") or {}, "$")
    if bound_only:
        return paths
    for name, mapping in profile.get("mappings", {}).items():
        if mapping.get("source") and name not in paths:
            paths[name] = {mapping["source"]}
    return paths


def matching_names(paths, source):
    return [name for name, pointers in paths.items() if source in pointers]


def mapped_source_for_path(profile, source_path):
    names = matching_names(scoped_sources(profile), source_path)
    return profile["mappings"][names[0]] if names else {}


def review_rows(suggestions, profile):
    """Display proposals separately. Every new review requires an explicit decision."""
    rows = []
    paths = scoped_sources(profile, bound_only=True)
    special = internal_sources(profile)
    previous = {r[0]:r[3] for r in profile.get("onboarding",{}).get("previous_work",[])
                if r[1]=="Retained" and r[2]=="confirm"}
    for source in suggestions["fields"]:
        path = source["path"]
        candidates = source["candidates"]
        best = candidates[0] if candidates else None
        names = matching_names(paths, path)
        existing = profile["mappings"][names[0]] if names else {}
        reviewed = profile.get("reviewed_sources", {}).get(path, {})
        use = special.get(path) if not existing else None
        prefill = best and not use and not source.get("draft_blocker") and best["confidence_score"] >= 80
        selected = (existing.get("field_key") or reviewed.get("field_key") or
                    previous.get(path) or (best["field_key"] if prefill else ""))
        reason = ("Verify generated binding" if existing and profile.get("generation") else
                  "Already mapped" if existing else "Confirm " + use if use else
                  "Review suggested match" if best else "No candidate. Use Catalog or explain exclusion.")
        if best and best.get("confidence_basis") and not use:
            if existing and existing["field_key"] != best["field_key"]:
                reason = "Template differs from the first suggestion. Check the selected key"
            reason += ". " + best["confidence_basis"]
            if source.get("draft_blocker") and source["draft_blocker"] not in reason:
                reason += ". " + source["draft_blocker"]
        if path in previous:
            reason = "Previous selection. Confirm again and justify manual keys. " + reason
        rows.append({
            "source_field_name": display_source_field_name(path), "source_path": path,
            "suggested_label": candidate_label(best, candidates) if best else "",
            "suggested_field_key": best["field_key"] if best else "",
            "confidence": best["confidence_score"] if best else "",
            "confidence_tier": best["confidence_tier"] if best else "",
            "alternates": ", ".join(candidate_label(c, candidates) for c in candidates[1:]),
            "reason": reason,
            "decision": "", "selected": selected, "notes": "",
            "types": ", ".join(source.get("types", [])),
            "origin": "\n".join(profile.get("onboarding", {}).get("origins", {}).get(path, [path])),
        })
    return rows


CONFIRMED_HEADERS = ["Mapping name", "LPA field key", "Status", "Source", "Constant",
                     "Transform", "Enum map", "On missing", "Reason"]


def confirmed_mapping_rows(profile):
    rows = []
    for name, mapping in sorted(profile.get("mappings", {}).items()):
        rows.append({
            "name": name, "field_key": mapping.get("field_key", ""), "status": mapping.get("status", ""),
            "source": mapping.get("source", ""), "constant": mapping.get("constant", ""),
            "transform": mapping.get("transform", ""),
            "enum_map": ", ".join(f"{key} -> {value}" for key, value in sorted(mapping.get("enum_map", {}).items())),
            "on_missing": mapping.get("on_missing", ""), "reason": mapping.get("reason", ""),
        })
    return rows


def review_values(row):
    return [row[key] for key in ("source_field_name", "source_path", "suggested_label",
            "suggested_field_key", "confidence", "confidence_tier", "alternates", "reason",
            "decision", "selected", "notes", "types", "origin")]


GUIDANCE = {
    "supporting_rows": ("Contract cross-checks", ["UID","Parent","Field","Cardinality","Illustration"]),
    "score_details": ("Score details", ["Path","Top key","Name points","Type points","Lineage","Conversion","Decision needed","Alternatives"]),
    "history_leads": ("Client history", ["Path","Previous key or exclusion","Observations","Action"]),
    "business_flow": ("Business flow", ["File","Line","Context","Output","Inputs","Operations or caller","Evidence"]),
    "conversion_rules": ("Conversion rules", ["Path","Transform","Operation","Basis","Missing policy"]),
    "resolutions": ("Contract evidence", ["UID","Source issue","Original","Canonical","Evidence","Declaration","Usage"]),
    "model_leads": ("Local matches", ["Path","Key","Term","Similarity","Shared terms","Trace context"]),
    "model_modules": ("Related modules", ["File outside resolved graph","Similarity","Shared terms"]),
    "calculations": ("Calculation inputs", ["Path","Contributing columns","Operations","Action"]),
    "conversions": ("Conversions", ["Path","Input paths","Observed pattern","Records","Action"]),
    "previous_work": ("Previous work", ["Path","Change","Prior use only","Prior key only"]),
}


def reference_tables(profile, catalog):
    tables = {"Confirmed mappings": [CONFIRMED_HEADERS, *[list(r.values()) for r in confirmed_mapping_rows(profile)]]}
    info = profile.get("onboarding", {})
    for key,(title,headers) in GUIDANCE.items():
        if info.get(key):
            tables[title] = [headers,*info[key]]
    if info.get("semantics"):
        tables["Terminology"] = [["Workflow path","Term evidence","Source","Catalog term","Key","Review"],*info["semantics"]]
    if info.get("orm_keys"):
        tables["ORM key checks"] = [["File","Line","Table","Local columns","Parent","Parent columns","SQL evidence"],*info["orm_keys"]]
    if info.get("orm_details"):
        tables["ORM details"] = [["File","Line","Model","Declaration","Member or columns","Target","Column or keys","Converter"],*info["orm_details"]]
    if info.get("draft_lineage"):
        tables["Draft lineage"] = [["Workflow path","SQL source","Code path","Observed operations","XML transform","Key","XML destination","Evidence"],*info["draft_lineage"]]
    if info.get("meaning"):
        tables["Definition matches"] = [["Workflow path","Review only","Term","Context","Matching words",
                                         "Source row","Catalog definition"],*info["meaning"]]
    if info.get("sample_evidence"):
        tables["Sample comparison"] = [["Workflow path","Present","Samples","Types","Leading keys","Review"],
                                       *info["sample_evidence"]]
    if info.get("calibration"):
        tables["Calibration"] = [["Source","Rank score","Estimated match rate","Training observations"],*info["calibration"]["rows"]]
    if info.get("dependency_edges"):
        tables["Dependencies"] = [["Source","Dependency","Evidence","Member"],*info["dependency_edges"]]
    if info.get("orm"):
        tables["ORM relationships"] = [["File","Line","Model","Member","Declaration","Target","Key or inverse","Target file or finding"],*info["orm"]]
    if info.get("dependencies"):
        tables["Injected services"] = [["File","Method","Receiver","Declared type"],*info["dependencies"]]
    if info.get("sql_joins"):
        tables["SQL joins"] = [["File","Left","Right","Observed predicates","Assessment","Missing predicates"],*info["sql_joins"]]
    if info.get("regression"):
        report = info["regression"]
        tables["Regression"] = [["Category","Path or approval ID","Finding"],
            ["Previous review",report["approval_id"],report["status"]],*report["differences"]]
    if info.get("services"):
        tables["Service lineage"] = [["Workflow member","Hop","Consumer file","Consumer function","Parameter","Read",
            "Producer file","Producer function","Output","Line","Input","Operations","Table","Column","SQL file"],
            *info["services"]["rows"]]
    if info.get("traces"):
        tables["Field traces"] = [["Output","Function","Code reference","Member","Model","Table","Column","Schema","Basis","Operations"],
            *[[t["output"],t["function"],t["path"]+" L"+str(t["line"]),t.get("member",""),
               t.get("model",""),t.get("table",""),t.get("column",""),t.get("schema",""),t.get("basis","SQL alias"),", ".join(t.get("operations",[]))] for t in info["traces"]]]
    evidence = info.get("binding_evidence")
    if evidence:
        tables["Binding evidence"] = [["Workflow path", "Action", "Leading key", "Catalog context", "Format",
                                       "Observed upstream formatting", "Transformation review", "Reason"], *evidence]
    references = profile.get("onboarding", {}).get("references")
    if references:
        tables["Source evidence"] = [["Workflow path", "Identifier", "Occurrences", "Up to five possible references. Verify each in source."], *references]
    if catalog:
        tables["Catalog"] = [["Field key", "Term", "Context", "XPath", "Format", "UID", "Source row"],
                             *[[f["key"], f["term"], f["context"], f["xpath"], f["format"], str(f["uid"]),
                                f["source"].get("row", "")] for f in catalog["fields"]]]
    return tables


def change_rows(profile):
    evidence = profile.get("onboarding", {})
    if not evidence.get("plan_id"):
        return []
    site = evidence.get("site")
    target = [["Method", site["function"]], ["Return line", site["line"]], ["Adapter", site["submit"]]] if site else []
    if evidence.get("route"):
        target.append(["Route", evidence["route"]["framework"]+" "+evidence["route"]["verb"]])
    if site and site.get("contract_file"):
        target.append(["Declaration", site["contract_file"] + " / " + site["contract"]])
    return [["Code decision", "PENDING_REVIEW"],
            ["Action", "Read workflow.diff and plan.json before approving these exact changes. Mapping approval alone cannot change code."],
            ["Rollback", "Approval also permits exact restoration with the original plan ID and receipt. Later edits block rollback."],
            ["Code authorization", "Trusted reviewer signature required" if evidence.get("reviewers_id") else "Named workbook approval"],
            ["Workflow", evidence["repository"]["workflow_file"]], *target,
            ["Plan ID", evidence["plan_id"]], ["Diff SHA-256", evidence["diff_sha256"]],
            *[["File", name] for name in evidence["change_paths"]]]


def export_review_workbook(suggestions, profile, output_path, catalog=None):
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    from openpyxl.workbook.defined_name import DefinedName
    from io import BytesIO
    from .common import write_bytes

    def add(sheet, values):
        sheet.append(values)
        for cell in sheet[sheet.max_row]:
            if cell.data_type == "f":
                cell.data_type = "s"  # Display untrusted field names and notes literally.

    def format_sheet(sheet, widths, header=1):
        for i, width in enumerate(widths, 1):
            sheet.column_dimensions[get_column_letter(i)].width = width
        for row in sheet.iter_rows():
            for cell in row:
                cell.alignment = Alignment(wrap_text=True, vertical="center")
                if cell.row == header:
                    cell.fill = PatternFill("solid", fgColor="163753")
                    cell.font = Font(color="FFFFFF", bold=True)
                elif sheet.title == "Mapping review" and (
                        (cell.row == 1 and cell.column in (2, 4)) or
                        (cell.row > 2 and 9 <= cell.column <= 11)):
                    cell.fill = PatternFill("solid", fgColor="D9F1FE")
        if sheet.title != "Instructions":
            sheet.freeze_panes = "C3" if header == 2 else "B2"
            sheet.auto_filter.ref = f"A{header}:{get_column_letter(len(widths))}{sheet.max_row}"

    workbook = Workbook()
    instructions = workbook.active
    instructions.title = "Instructions"
    for line in [
        "Client mapping review",
        "Review every source path. The blue cells accept your decisions. Confidence is only a suggestion.",
        "For an XML field, choose confirm in I and verify the key in J. Filter Catalog by term or context and copy the exact field key for a missing or incorrect match.",
        "Explain a manual match in K. A new target must be bound in the XML template before it can pass.",
        "Choose relationship for links, lifecycle for operation identifiers or operand for calculation inputs. Leave J empty for these decisions.",
        "To exclude an unused field, clear J and explain why in K. Never exclude a field used by the application graph or XML template.",
        "Enter your name in D1. Set B1 to APPROVED only after completing every row, or choose REJECTED. Save the workbook in place.",
        "Changing evidence, protected columns or the mapping inventory requires a fresh review.",
    ]:
        add(instructions, [line])
    format_sheet(instructions, [110])
    sheet = workbook.create_sheet("Mapping review")
    add(sheet, ["Review status", "PENDING_REVIEW", "Client reviewer", "", "Review ID",
                review_id(suggestions, profile)])
    add(sheet, REVIEW_HEADERS)
    for row in review_rows(suggestions, profile):
        add(sheet, review_values(row))
    format_sheet(sheet, [24, 44, 34, 29, 14, 17, 42, 48, 22, 30, 42, 16, 46], 2)
    for i in range(3, sheet.max_row + 1):
        sheet.row_dimensions[i].height = 80
    for title, rows in reference_tables(profile, catalog).items():
        table = workbook.create_sheet(title)
        for row in rows:
            add(table, row)
        widths = [28, 36, 32, 84, 22, 12, 14] if title == "Catalog" else [33, 26, 18, 42, 18, 16, 38, 16, 56]
        if title in {row[0] for row in GUIDANCE.values()}:
            widths = [46,42,40,28,48,60][:len(rows[0])]
            add(instructions, [title+" is advisory. Similarity is not confidence. Recheck every decision and binding."])
        if title in ("Terminology","ORM details","ORM key checks","Draft lineage"):
            widths = [44,38,54,36,26,30,80,26][:len(rows[0])]
            add(instructions, ["Static leads require client verification. Check the final field_lineage in the binding preview after decisions."])
        if title == "Definition matches":
            widths = [44,26,38,24,22,12,84]
            for i in range(2,table.max_row+1):
                table.row_dimensions[i].height = 90
            add(instructions, ["Definition matches are leads only. Verify workbook context and explain manual choices."])
        if title == "Sample comparison":
            add(instructions, ["Compare all samples. Resolve representation and optionality differences before approving."])
            widths = [50,12,12,22,46,58]
        if title == "Calibration":
            widths=[56,16,26,26]
            add(instructions, ["Estimated match rates summarize labeled training examples. Confirm every field independently."])
        if title == "SQL joins":
            widths = [30,25,25,65,32,55]
            add(instructions, ["Verify join cardinality, identity and full composite keys. Static SQL leads never authorize a mapping."])
        if title in ("Dependencies","ORM relationships"):
            widths = [35,35,25,65] if title=="Dependencies" else [32,10,25,25,32,26,22,38]
            add(instructions, ["Review static dependencies and keys. See dependency-graph.json for all rows beyond the first 1,000."])
        if title == "Injected services":
            widths = [42,35,28,44]
        if title == "Regression":
            widths = [24,72,55]
            add(instructions, ["Review baseline changes. No prior decisions or authorization are carried forward."])
        if title == "Service lineage":
            widths = [30,9,34,35,20,22,34,35,22,9,22,28,22,22,34]
            add(instructions, ["Service connections are client declarations. Verify each hop, units and transport contract."])
        if title == "Field traces":
            widths = [32,32,40,26,26,26,26,36,26,32]
        if title == "Binding evidence":
            widths = [48, 19, 30, 34, 20, 24, 44, 60]
            for i in range(2, table.max_row + 1):
                table.row_dimensions[i].height = 76
            add(instructions, ["Filter Binding evidence by Action. Verify upstream formatting against code. Explain blocked choices and overrides in K on Mapping review."])
        if title == "Source evidence":
            widths = [46, 25, 16, 90]
            for i in range(2, table.max_row + 1):
                table.row_dimensions[i].height = 76
        format_sheet(table, widths)
    if profile.get("generation"):
        table = workbook.create_sheet("Binding review")
        add(table, ["Binding preview SHA-256", ""])
        add(table, ["Client action", "Complete every mapping row. Run onboard again to produce binding-preview.json. Review its scope, pointers, transforms, rules and XML order. Paste the verified SHA-256 in B1 only to approve those exact bindings."])
        add(table, ["Product scope", profile["generation"]["scope_description"]])
        format_sheet(table, [34, 85])
        table.row_dimensions[2].height = 70
        table.auto_filter.ref = None
        table["B1"].fill = PatternFill("solid", fgColor="D9F1FE")
        table["B1"].font = Font(color="163753", bold=True)
        add(instructions, ["For generated templates, follow the Binding review tab to approve the exact preview."])
    changes = change_rows(profile)
    if changes:
        table = workbook.create_sheet("Workflow change")
        for row in changes:
            add(table, row)
        format_sheet(table, [24, 80])
        table.auto_filter.ref = None
        table["B1"].fill = PatternFill("solid", fgColor="D9F1FE")
        table["B1"].font = Font(color="163753", bold=True)
        validation = DataValidation(type="list", formula1="=ReviewStatus", showErrorMessage=True)
        table.add_data_validation(validation)
        validation.add("B1")
        add(instructions, ["Review workflow.diff separately. Record the code decision in Workflow change B1."])
    lists = workbook.create_sheet("Validation lists")
    lists.sheet_state = "hidden"
    for name, col, options, target in [
        ("ReviewStatus", "A", ["PENDING_REVIEW", "APPROVED", "REJECTED"], "B1"),
        ("Decision", "B", ["confirm", "relationship", "lifecycle", "operand", "exclude"], f"I3:I{max(3, sheet.max_row)}"),
    ]:
        for i, choice in enumerate(options, 1):
            lists[f"{col}{i}"] = choice
        workbook.defined_names.add(DefinedName(name, attr_text=f"'Validation lists'!${col}$1:${col}${len(options)}"))
        validation = DataValidation(type="list", formula1="=" + name, allow_blank=True, showErrorMessage=True)
        validation.error = "Choose a value from the list."
        sheet.add_data_validation(validation)
        validation.add(target)
    buffer = BytesIO()
    workbook.save(buffer)
    write_bytes(output_path, buffer.getvalue())
    return {"review_count": sheet.max_row - 2, "output": str(output_path)}


def import_review_workbook(path, suggestions, profile, catalog, *, require_catalog=False):
    workbook = load_workbook(path, read_only=True, data_only=False)
    try:
        required = {"Instructions", "Mapping review", "Confirmed mappings", "Validation lists"}
        for key, title in (("orm_keys","ORM key checks"),("semantics","Terminology"),("orm_details","ORM details"),("draft_lineage","Draft lineage"),("dependency_edges","Dependencies"),("orm","ORM relationships"),("sql_joins","SQL joins"),("calibration","Calibration"),("dependencies","Injected services"),("services","Service lineage"),("regression","Regression"),("meaning","Definition matches"), ("sample_evidence","Sample comparison"), ("traces","Field traces")):
            if profile.get("onboarding", {}).get(key):
                required.add(title)
        if profile.get("onboarding", {}).get("binding_evidence"):
            required.add("Binding evidence")
        if profile.get("onboarding", {}).get("references"):
            required.add("Source evidence")
        if profile.get("generation"):
            required.add("Binding review")
        required.update(title for key,(title,_) in GUIDANCE.items() if profile.get("onboarding",{}).get(key))
        changes = change_rows(profile)
        if changes:
            required.add("Workflow change")
        if require_catalog:
            required.add("Catalog")
        if not required.issubset(workbook.sheetnames):
            raise LPAError("Review workbook is missing sheets: " + ", ".join(sorted(required - set(workbook.sheetnames))))

        def rows(title):
            for row in workbook[title].iter_rows():
                if any(cell.data_type in ("f", "e") for cell in row):
                    raise LPAError("Formulas and error cells are not valid review evidence")
                yield ["" if cell.value is None else cell.value for cell in row]

        binding_hash = ""
        if profile.get("generation"):
            design = list(rows("Binding review"))
            if (len(design) != 3 or len(design[0]) != 2 or design[0][0] != "Binding preview SHA-256"
                    or design[2] != ["Product scope", profile["generation"]["scope_description"]]):
                raise LPAError("Invalid binding approval sheet")
            binding_hash = str(design[0][1]).strip().lower()
        code_decision = "NO_PLAN"
        if changes:
            actual = list(rows("Workflow change"))
            if not actual or len(actual[0]) != 2:
                raise LPAError("Missing workflow decision")
            code_decision = actual[0][1]
            if code_decision not in ("PENDING_REVIEW", "APPROVED", "REJECTED"):
                raise LPAError("Invalid workflow decision")
            changes[0][1] = code_decision
            if actual != changes:
                raise LPAError("Workflow plan details changed. Export a fresh review.")
        records = rows("Mapping review")
        first = next(records, [])
        identity = review_id(suggestions, profile)
        if (len(first) < 6 or first[0:5:2] != ["Review status", "Client reviewer", "Review ID"]
                or first[5] != identity or next(records, []) != REVIEW_HEADERS):
            raise LPAError("Review workbook is stale or has an invalid header. Export a fresh review.")
        status = str(first[1]).strip().upper()
        reviewer = first[3].strip() if isinstance(first[3], str) else ""
        if status not in ("PENDING_REVIEW", "APPROVED", "REJECTED"):
            raise LPAError("Invalid workbook review status")
        for title, expected in reference_tables(profile, catalog if "Catalog" in workbook.sheetnames else None).items():
            if list(rows(title)) != expected:
                raise LPAError("Review reference table changed. Export a fresh review.")
        expected = {r["source_path"]: review_values(r) for r in review_rows(suggestions, profile)}
        responses = []
        for cells in records:
            if not any(cells):
                continue
            key = cells[1]
            original = expected.pop(key, None)
            if original is None or cells[:8] != original[:8] or cells[11:] != original[11:]:
                raise LPAError("Duplicate, unknown or changed review row. Export a fresh review.")
            responses.append(dict(source_path=key, decision=str(cells[8]).strip().lower(),
                                  selected=str(cells[9]).strip(), notes=str(cells[10]).strip()))
        if expected:
            raise LPAError("Missing review rows. Restore all source paths before approval.")
    finally:
        workbook.close()
    by_path = {row["path"]: row for row in suggestions["fields"]}
    result = apply_review_responses(responses, by_path, profile, catalog)
    result.update(spreadsheet_status=status, reviewer=reviewer, review_id=identity, binding_hash=binding_hash)
    result["profile"]["mapping_review"].update(code_decision=code_decision, spreadsheet_status=status, reviewer=reviewer, review_id=identity)
    return result


def resolve_bindings(profile, reviewed):
    """Bind only an explicitly declared vacant target in the same repeat scope."""
    mappings = dict(profile["mappings"])
    paths = scoped_sources(profile, bound_only=True)
    for path, item in reviewed.items():
        if item["decision"] != "confirm":
            continue
        existing = matching_names(paths, path)
        if existing:
            for name in existing:
                mapping = mappings[name]
                if mapping.get("status") == "unreviewed" and mapping.get("reason"):
                    mappings[name] = {**mapping, "status": "confirmed"}
            continue
        vacant = [n for n, m in mappings.items() if m.get("field_key") == item["field_key"]
                  and m.get("status") == "unreviewed" and m.get("reason")
                  and not {"source", "constant", "override_source"}.intersection(m)]
        if len(vacant) != 1:
            continue
        name = vacant[0]
        slot = mappings[name]
        probe = {**profile, "mappings": {**mappings, name: {**slot, "source": "@"}}}
        scopes = scoped_sources(probe)[name]
        if len(scopes) != 1:
            continue
        scope = next(iter(scopes))
        if scope == "@" or not (path == scope or path.startswith(scope + "/")):
            continue
        suffix = path[len(scope):]
        if "*" in suffix.split("/"):
            continue
        mappings[name] = {**slot, "source": ("$" if scope == "$" else "@") + suffix,
                          "status": "confirmed", "reason": slot["reason"] + " " + item["reason"]}
    return {**profile, "mappings": mappings}


def apply_review_responses(responses, suggestions_by_path, profile, catalog):
    applied, unresolved, rejected, reviewed = [], [], [], {}
    paths = scoped_sources(profile, bound_only=True)
    special = internal_sources(profile)
    catalog_keys = {f["key"]: f["term"] for f in catalog["fields"]}
    seen = set()
    for response in responses:
        path, decision, selected, notes = (response[k] for k in ("source_path", "decision", "selected", "notes"))
        def reject(reason):
            rejected.append({"source_path": path, "reason": reason})
        if path in seen or path not in suggestions_by_path:
            reject("Duplicate or unknown source path")
            continue
        seen.add(path)
        if not decision:
            unresolved.append(path)
            continue
        source = suggestions_by_path[path]
        existing = (set() if profile.get("generation") else
                    {profile["mappings"][n]["field_key"] for n in matching_names(paths, path)})
        use = special.get(path) if not existing else None
        item = {"decision": decision, "reason": notes}
        if decision == "confirm":
            candidates = source["candidates"]
            offered = {c["field_key"] for c in candidates}
            matches = [c["field_key"] for c in candidates if candidate_label(c, candidates) == selected]
            key = selected if selected in catalog_keys else matches[0] if len(matches) == 1 else None
            if any(f["key"]==key and f.get("conditionality")=="N/A" for f in catalog["fields"]):
                reject("Unused catalog fields cannot be selected")
                continue
            if not key or key not in catalog_keys or use:
                reject("Select a valid catalog key or the configured internal use")
                continue
            if existing and existing != {key}:
                reject("Selection conflicts with the XML binding. Revise the template and review again.")
                continue
            override = profile.get("onboarding", {}).get("binding_evidence") and (
                source.get("draft_blocker") or not candidates or key != candidates[0]["field_key"])
            if (override or (key not in offered and key not in existing)) and not notes.strip():
                reject("Manual catalog choices need a rationale")
                continue
            item.update(field_key=key, reason=notes or "Client confirmed the selected field.")
        elif decision in ("relationship", "lifecycle","operand"):
            if decision != use or selected:
                reject("Internal decision must match a configured pointer with no XML key")
                continue
            item["reason"] = notes or "Client confirmed the configured " + use + " use."
        elif decision == "exclude":
            if not notes.strip() or selected or existing or use:
                reject("Only unused fields may be excluded. Clear the key and give a reason.")
                continue
        else:
            reject("Unknown decision")
            continue
        reviewed[path] = item
        applied.append({"source_path": path, "decision": decision, "term": catalog_keys.get(item.get("field_key"), "")})
    unresolved.extend(sorted(set(suggestions_by_path) - seen))
    if not profile.get("generation"):
        profile = resolve_bindings(profile, reviewed)
    profile = {**profile, "reviewed_sources": reviewed,
               "excluded_sources": sorted(k for k,v in reviewed.items() if v["decision"] == "exclude"),
               "mapping_review": {
                   "status": "completed" if reviewed and not unresolved and not rejected else "review_required",
                   "applied_count": len(applied), "unresolved_count": len(unresolved),
                   "rejected_count": len(rejected), "client_approved": False}}
    return {"review_import_format": 2, "profile": profile, "applied": applied,
            "unresolved": unresolved, "rejected": rejected}


GAP_HEADERS = ["Source field (your data)", "Best catalog match found", "Match confidence",
               "Why it wasn't auto-mapped", "Other possible matches",
               "Your answer: which LPA catalog field is this? (leave blank if none)", "Notes (optional)"]


def export_gap_workbook(rows, output_path):
    workbook = Workbook()
    cover = workbook.active
    cover.title = "Instructions"
    cover.append(["This file lists source fields without a confident LPA catalog match."])
    cover.append(["Enter a candidate label or exact catalog key. Explain manual choices in Notes."])
    cover.append(["A blank answer stays unresolved. Use the mapping review workbook to explain and approve an exclusion."])
    sheet = workbook.create_sheet("Gaps")
    sheet.append(GAP_HEADERS)
    for row in rows:
        sheet.append([row["source_field_name"], row["best_candidate_label"] or "",
                      row["best_candidate_confidence"], row["reason_excluded"],
                      ", ".join(row["alternate_candidate_labels"]), "", ""])
    workbook.save(output_path)
    return {"gap_count": len(rows), "output": str(output_path)}


def import_gap_workbook(path, suggestions, profile, catalog):
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        if "Gaps" not in workbook.sheetnames:
            raise LPAError("Gap workbook is missing the 'Gaps' sheet")
        sheet = workbook["Gaps"]
        if list(next(sheet.values)) != GAP_HEADERS:
            raise LPAError("Gap workbook header does not match the exported format; re-export and re-answer")
        by_name = gap_sources(suggestions)
        responses = []
        for cells in sheet.iter_rows(min_row=2, values_only=True):
            if not cells or not cells[0] or not cells[5]:
                continue
            responses.append({"source_field_name": cells[0], "answer": str(cells[5]).strip(), "notes": cells[6] or ""})
    finally:
        workbook.close()
    return apply_gap_responses(responses, by_name, profile, catalog)


def apply_gap_responses(responses, suggestions_by_name, profile, catalog):
    applied, rejected = [], []
    for response in responses:
        name = response["source_field_name"]
        answer = response.get("answer", "")
        if not answer:
            continue
        source = suggestions_by_name.get(name)
        if source is None:
            rejected.append({"source_field_name": name, "reason": "Unknown source field; not in current suggestions"})
            continue
        candidates = source["candidates"]
        matches = [c for c in candidates if candidate_label(c, candidates) == answer]
        notes = (response.get("notes") or "").strip()
        manual = next((f for f in catalog["fields"] if f["key"] == answer), None)
        if manual and notes:
            match = {"field_key": answer, "term": manual["term"], "confidence_score": None,
                     "confidence_tier": "manual", "confidence_basis": "client_rationale"}
        elif len(matches) == 1:
            match = matches[0]
        else:
            rejected.append({"source_field_name": name, "reason": "Select a candidate or exact catalog key with notes"})
            continue
        reason = f"Customer gap-document response: selected '{answer}' for source field '{name}'."
        if notes:
            reason += f" Customer note: {notes}"
        mapping_name = name
        suffix = 2
        while mapping_name in profile["mappings"]:
            mapping_name = f"{name}-{suffix}"
            suffix += 1
        profile = {**profile, "mappings": {**profile["mappings"], mapping_name: {
            "field_key": match["field_key"], "status": "confirmed", "reason": reason, "source": source["path"],
            "confidence_score": match["confidence_score"], "confidence_tier": match["confidence_tier"],
            "confidence_basis": match["confidence_basis"],
        }}}
        applied.append({"source_field_name": name, "field_key": match["field_key"], "term": match["term"]})
    return {"import_format": 1, "profile": profile, "applied": applied, "rejected": rejected}
