"""Repeatable local inspection, drafting and explicit client review."""
import hashlib
from pathlib import Path

from .approval import approval_id, require_approval, internal_sources, shape
from .assistance import mapping_audit, suggest_mappings
from .binding_generation import binding_options, generated_profile
from .binding_evidence import review_evidence
from .field_lineage import lineage
from .meaning import meaning_evidence
from .calculations import observations
from .sample_review import compare_samples, union_report
from .lineage import infer_lineage
from .source_index import source_references
from .common import LPAError, digest, file_hash, read_json, write_bytes, write_json
from .dashboard import dashboard
from .discovery import discover
from .gaps import export_review_workbook, import_review_workbook, scoped_sources
from .mapping import check_profile
from .repository import application_language, inspect_repository
from .workflow_discovery import proposed_plan, scan
from .requirements_policy import POLICY_VERSION


def repository_identity(root, workflow_file, inventory=None):
    report = inventory or inspect_repository(root)
    if report["truncated"]:
        raise LPAError("Choose a smaller repository scope for a complete inventory")
    language = application_language(root, workflow_file)
    from .regression import sources
    paths = sources(report)
    if workflow_file not in paths:
        raise LPAError("Workflow file must be part of the inspected application")
    return {"repository_id": digest(str(Path(root).resolve())), "workflow_file": workflow_file,
            "language": language, "source_sha256": digest(paths)}


def check_repository_approval(profile, root, workflow_file=None):
    require_approval(profile, client=True)
    from .service_lineage import contract_current
    if not contract_current(profile):
        raise LPAError("Service contract changed or missing. Repeat onboarding.")
    expected = profile.get("onboarding", {}).get("repository")
    if not expected or expected != repository_identity(root, workflow_file or expected["workflow_file"]):
        raise LPAError("Client approval does not match this repository and workflow. Repeat onboarding.")


def review_result(workbook, suggestions, profile, catalog):
    """Read a saved client decision. A selected key alone does not create an XML binding."""
    original = file_hash(workbook)
    result = import_review_workbook(workbook, suggestions, profile, catalog, require_catalog=True)
    if original != file_hash(workbook):
        raise LPAError("Review workbook changed during import")
    reviewed = result["profile"]
    review = reviewed["mapping_review"]
    pending = {}
    if profile.get("generation") and review["status"] == "completed":
        if not profile.get("onboarding"):
            raise LPAError("Generated bindings must be reviewed through onboard")
        try:
            preview = generated_profile(profile["client_id"], catalog, suggestions, profile["generation"],
                                        reviewed["reviewed_sources"])
            check_profile(preview, catalog)
        except LPAError as exc:
            pending = {"status": "BINDINGS_UNRESOLVED", "reason": str(exc)}
        else:
            reviewed.update(preview)
            path = Path(workbook).with_name("binding-preview.json")
            from .common import json_bytes
            payload = json_bytes({**preview, "review_id": result["review_id"],
                                  "field_lineage":lineage(preview,catalog,profile["onboarding"]),
                                  "source_decisions": reviewed["reviewed_sources"]})
            expected = hashlib.sha256(payload).hexdigest()
            current = path.is_file() and file_hash(path) == expected
            if not current or result["binding_hash"] != expected:
                if not current:
                    write_bytes(path, payload)
                pending = {"status": "BINDING_REVIEW_REQUIRED", "preview": str(path), "sha256": expected,
                           "reason": "Review the generated preview and paste its SHA-256 into Binding review B1."}
            else:
                review["binding_sha256"] = expected
    audit = mapping_audit(suggestions, reviewed, catalog)
    review.update(audit_status=audit["status"], review_status=audit["review_status"])
    status = result["spreadsheet_status"]
    details = {"workbook": str(workbook), "audit_status": audit["status"],
               "unresolved": result["unresolved"], "rejected": result["rejected"],
               "unbound": [r["path"] for r in audit["reviewed_unbound_fields"]]}
    if pending and status != "REJECTED":
        return {**details, **pending}, reviewed, audit
    if status == "APPROVED":
        if not result["reviewer"]:
            status, details["reason"] = "REVIEW_REQUIRED", "Enter the client reviewer in D1"
        elif review["status"] != "completed" or audit["review_status"] != "pass":
            status = "REVIEW_REQUIRED"
        elif audit["status"] != "pass":
            status = "REVIEWED_NOT_READY"
        elif reviewed.get("synthetic"):
            status, details["reason"] = "REVIEWED_NOT_READY", "Synthetic fixtures cannot authorize a client"
        else:
            try:
                check_profile(reviewed, catalog)
            except LPAError as exc:
                status, details["reason"] = "REVIEWED_NOT_READY", str(exc)
            else:
                required = set(reviewed.get("lifecycle_sources", {}).values())
                for name, pointers in scoped_sources(reviewed).items():
                    if reviewed["mappings"][name].get("on_missing") != "omit":
                        required.update(p for p in pointers if "/*" not in p and p in suggestions["shape"])
                review.update(client_approved=True, shape=suggestions["shape"], required_paths=sorted(required),
                              workbook_path=str(Path(workbook).resolve()), workbook_sha256=original,
                              policy_version=POLICY_VERSION)
                review["approval_id"] = approval_id(reviewed)
                status = "ready"
    return {**details, "status": status}, reviewed, audit


def source_origins(raw, suggestions, origins):
    raw_paths = {r["path"] for r in discover(raw)["fields"] if set(r["types"]) - {"array", "object"}}
    target_paths = {r["path"] for r in suggestions["fields"]}
    if not isinstance(origins, dict) or set(origins) != target_paths:
        raise LPAError("Origins must list each normalized path exactly once")
    used = set()
    for source_paths in origins.values():
        if not isinstance(source_paths, list) or not source_paths or not all(isinstance(p, str) for p in source_paths):
            raise LPAError("Each normalized field requires a list of raw source paths")
        used.update(source_paths)
    if used != raw_paths:
        raise LPAError("Origins omit or reference unknown source fields. Reconcile the raw application first.")
    return origins


def onboard(args, catalog, config_path, schema_root, keys=None, verifier=None, source_book=None):
    if not args.out:
        raise LPAError("Supply --out outside the repository for the local review files")
    root, out = Path(args.repository).resolve(), Path(args.out).resolve()
    if out.is_relative_to(root):
        raise LPAError("Store the review outside the client repository")
    if args.origins and not args.source:
        raise LPAError("Supply --source when specifying --origins")
    inventory = inspect_repository(root)
    selection = scan(root, args.workflow_file, inventory, args.workflow_method)
    capture = getattr(args, "capture_plan", False)
    assembly = selection["assembly"] if args.workflow_file and not args.plan else None
    if capture:
        from .capture_plan import propose
        plan = propose(args, selection, inventory)
    if not (selection["selected"] or assembly) and (not args.workflow_file or args.workflow_method or (selection["candidates"] and not args.plan)):
        return selection, 2
    workflow = args.workflow_file or selection["selected"]["path"]
    client_id = args.client_id or root.name
    if not capture:
        plan = proposed_plan(root, workflow, selection["selected"], args.plan)
    data = read_json(args.input)
    samples = [data, *(read_json(path) for path in args.sample)]
    if any(not isinstance(item, dict) or "__lpa" in item or "__relationships" in item for item in samples):
        raise LPAError("Supply an application object without managed identifiers")
    if len({digest(item) for item in samples}) != len(samples):
        raise LPAError("Provide distinct application samples")
    reports = [suggest_mappings(item, catalog) for item in samples]
    suggestions = union_report(reports) if len(samples)>1 else reports[0]
    evidence = {"repository": repository_identity(root, workflow, inventory),
                "shape": suggestions["shape"]}
    if getattr(args,"baseline_review",None):
        from .regression import compare
        from .runtime import Toolkit
        if Path(args.baseline_review).resolve()==out:
            raise LPAError("Start a separate session to compare with a prior review")
        evidence["regression"] = compare(root,args.baseline_review,keys,Toolkit(config_path),samples,inventory)
    if keys is not None:
        evidence["reviewers_id"] = digest(keys)
    if verifier:
        evidence["build_verifier"] = verifier
    evidence.update(contract_version=1, sample_count=len(samples), sample_set_id=digest(samples))
    if (selection["selected"] or assembly) and not args.plan:
        evidence["site"] = selection["selected"] or {**assembly, "submit": "Local capture only" if capture else "No adapter. Mapping review only"}
        for section in ("dependencies","joins","business_flow"):
            if selection["evidence"].get(section):
                evidence["sql_joins" if section=="joins" else section]=selection["evidence"][section]
        site = evidence["site"]
        for route in selection["evidence"]["routes"]:
            if route["path"] == site["path"] and route["function"] == site["function"]:
                evidence["route"] = route
        if selection["evidence"]["field_traces"]:
            evidence["traces"] = selection["evidence"]["field_traces"]
    if "site" in evidence and selection["evidence"].get("service_candidates"):
        evidence["service_candidates"] = selection["evidence"]["service_candidates"]
    if getattr(args,"service_map",None):
        from .service_lineage import trace_services
        if "site" not in evidence:
            raise LPAError("Service evidence requires a selected workflow")
        declared_services = read_json(args.service_map)
        evidence["services"] = trace_services(inventory,selection["evidence"],declared_services)
        evidence["services"]["contract_path"] = str(Path(args.service_map).resolve())
        selection["evidence"]["services"] = evidence["services"]
    from .dependency_graph import graph
    analysis = graph(inventory, {"path":workflow}, evidence.get("services"))
    selection["evidence"]["graph"] = analysis
    evidence["graph_id"] = analysis["graph_id"]
    evidence["dependency_edges"] = analysis["edges"][:1000]
    evidence["orm_keys"] = analysis["orm_keys"]
    evidence["orm_details"] = analysis["orm_details"]
    evidence["orm"] = analysis["relationships"][:1000]
    evidence["graph_counts"] = [len(analysis[k]) for k in ("nodes","edges","relationships","unresolved_imports")]
    if plan:
        evidence.update(plan_id=plan["plan_id"], diff_sha256=hashlib.sha256(plan["diff"].encode()).hexdigest(),
                        change_paths=[f["path"] for f in plan["files"]])
    if args.source:
        raw = read_json(args.source)
        raw_shape = shape(raw)
        if args.origins:
            origins, joins = read_json(args.origins), []
        else:
            origins, joins, changes = infer_lineage(raw, data)
            if changes:
                evidence["observed_formats"] = changes
        evidence.update(raw_shape=raw_shape, origins=source_origins(raw, reports[0], origins),
                        joins=joins, origin_basis="declared" if args.origins else "inferred from sample pair")
        changes = observations(raw, data, origins)
        if changes:
            evidence.setdefault("observed_formats", {}).update(changes)
    evidence["references"] = source_references(inventory, selection["evidence"],
        [row["path"] for row in suggestions["fields"]], evidence.get("origins", {}))
    seed = read_json(args.profile) if args.profile else None
    if seed is not None and (seed.get("synthetic") or seed.get("catalog_id") != catalog["catalog_id"]
                             or seed.get("client_id") != client_id):
        raise LPAError("Use a client-specific binding profile for this client and catalog")
    if seed is not None and "generation" in seed:
        raise LPAError("Use --binding-options for generated bindings")
    supplied = read_json(args.binding_options) if args.binding_options else {}
    original_options = supplied
    if isinstance(supplied,dict) and ("form_fields" in supplied or "form_columns" in supplied):
        from .form_evidence import from_columns
        evidence["form_source"] = {"file":str(Path(args.binding_options).resolve()),"identity":digest(supplied)}
        supplied = from_columns(supplied,evidence)
    if getattr(args,"glossary",None):
        if seed is not None or not isinstance(supplied,dict) or "glossary" in supplied:
            raise LPAError("Use one glossary with generated bindings")
        glossary = read_json(args.glossary)
        evidence["glossary_source"] = {"file":str(Path(args.glossary).resolve()),"identity":digest(glossary)}
        supplied["glossary"] = glossary
    options = None if seed is not None else binding_options(data,suggestions,supplied)
    if options is not None and not options["application_graph"] and "application_graph" not in supplied:
        from .relationship_discovery import recover
        recovered, explanation = recover(samples, suggestions, selection["evidence"])
        evidence["relationship_discovery"] = explanation
        if isinstance(explanation, dict) and explanation.get("partial_structure"):
            evidence["partial_structure"] = explanation["partial_structure"]
        if recovered:
            options["application_graph"] = recovered
    from .reconciliation import review_catalog, corroborate
    contract = review_catalog(catalog,schema_root)
    evidence["contract_identity"] = contract["identity"]
    evidence["resolutions"] = contract["rows"]
    if source_book:
        evidence["supporting_rows"] = corroborate(catalog,source_book,contract["rows"])
    evidence["schema_exceptions"] = contract["exceptions"]
    from .local_model import related_modules, mapping_leads
    from .transform_discovery import discover as conversions, calculations
    from .review_guidance import incremental
    evidence["model_modules"] = related_modules(inventory, evidence.get("site"), analysis)
    observed = getattr(args,"observe_source",None)
    if observed:
        upstream = [read_json(path) for path in observed]
        evidence["observation_set"] = {"files":[str(Path(p).resolve()) for p in observed], "identity":digest(upstream)}
        evidence["conversions"] = conversions(upstream,samples,(options or seed).get("application_graph"))
    elif args.source:
        evidence["conversions"] = conversions([raw],[data],(options or seed).get("application_graph"))
    suggestions = compare_samples(samples, reports, catalog, options, evidence)
    if options is not None and suggestions["suggestion_format"] == 3:
        from .semantics import leads
        evidence["model_leads"] = mapping_leads(catalog,suggestions,options,evidence)
        evidence["semantics"] = leads(catalog,suggestions,options)
        evidence["meaning"] = meaning_evidence(catalog, suggestions, options, evidence)
        evidence["binding_evidence"] = review_evidence(suggestions, options, evidence.get("observed_formats", {}))
    if getattr(args,"calibration",None):
        from .calibration import evidence as calibration_evidence
        if suggestions["suggestion_format"]!=3:
            raise LPAError("Calibration requires scoped generated bindings")
        evidence["calibration"]=calibration_evidence(read_json(args.calibration),catalog,suggestions,client_id,samples)
    evidence["seed_id"] = digest(seed if seed is not None else options)
    draft = dict(seed) if seed is not None else generated_profile(client_id, catalog, suggestions, options)
    if options is not None:
        from .conversions import display
        evidence["conversion_rules"] = display(options["transforms"])
        draft["generation"] = options
    for name in ("reviewed_sources", "mapping_review", "excluded_sources"):
        draft.pop(name, None)
    if options is not None:
        evidence["draft_lineage"] = lineage(draft,catalog,evidence)
        evidence["calculations"] = calculations(evidence)
    if options is not None:
        from .first_contact import review_leads
        advisory = review_leads(samples, catalog, suggestions, options, evidence)
        if advisory:
            evidence.setdefault("semantics", []).extend(advisory)
    draft["onboarding"] = evidence
    draft["mapping_review"] = {"status": "pending", "client_approved": False}
    incremental(draft,suggestions,analysis,inventory,getattr(args,"baseline_review",None))
    from .confidence import learn, explain
    learn(getattr(args,"learn_review",[]),draft,root,keys,config_path,inventory)
    if suggestions["suggestion_format"] == 3:
        evidence["score_details"] = explain(suggestions,evidence)
    special = internal_sources(draft)
    workbook, draft_path = out/"review.xlsx", out/"draft.json"
    if not out.exists():
        out.mkdir(parents=True, mode=0o700)
        if options is not None:
            exported = dict(options)
            if "form_columns" in original_options:
                # Keep column declarations reproducible. Never flatten away the trace requirement.
                exported["form_columns"] = original_options["form_columns"]
                exported["form_fields"] = original_options.get("form_fields", {})
            write_json(out/"binding-options.json", exported)
        if args.source:
            write_json(out/"origins.json", evidence["origins"])
        if "services" in evidence:
            write_json(out/"service-contract.json",declared_services)
        if "service_candidates" in evidence:
            write_json(out/"service-candidates.json",evidence["service_candidates"])
        if "regression" in evidence:
            write_json(out/"regression.json",evidence["regression"])
        if options is not None and advisory:
            write_json(out/"additional-leads.json", advisory)
        if "relationship_discovery" in evidence:
            write_json(out/"relationship-review.json", evidence["relationship_discovery"])
        write_json(out/"dependency-graph.json",analysis)
        write_json(out/"workflow-evidence.json", selection["evidence"])
        if plan:
            write_json(out/"plan.json", plan)
            write_bytes(out/"workflow.diff", plan["diff"].encode())
        write_json(out/"repository.json", inventory)
        write_json(out/"discovery.json", discover(data))
        if len(samples)>1:
            write_json(out/"sample-evidence.json", evidence["sample_evidence"])
        if args.source:
            write_json(out/"raw-discovery.json", discover(raw))
        write_json(out/"suggestions.json", suggestions)
        write_json(draft_path, draft)
        audit = mapping_audit(suggestions, draft, catalog)
        write_json(out/"audit-before.json", audit)
        export_review_workbook(suggestions, draft, workbook, catalog)
        dashboard(out,suggestions,draft,audit,{})
        return {"status": "PENDING_REVIEW", "dashboard": str(out/"dashboard.html"), "workbook": str(workbook), "draft": str(draft_path),
                "workflow": workflow, "method": evidence.get("site", {}).get("function"), "diff": str(out/"workflow.diff") if plan else None,
                "generated_bindings": len(draft["mappings"]) if options is not None else None,
                "inferred_joins": evidence.get("joins", []),
                "needs_template": not bool(draft.get("template")) or (options is not None and not draft.get("application_graph")),
                "next": ("Copy binding-options.json, review graph and transforms, add scope and evidence, then use --binding-options in a fresh directory."
                         if options is not None and not options.get("scope_description") else
                         "Complete the binding profile and start a fresh review with --profile before sign-off."
                         if not draft.get("template") else
                         "Review the workbook and workflow.diff, then repeat the command." if plan else
                         "Mapping review only. Supply --plan in a fresh session to authorize code edits."),
                "language": evidence["repository"]["language"], "fields": len(suggestions["fields"]),
                "sample_count": len(samples),
                "schema_exceptions": evidence.get("schema_exceptions", {}),
                "observed_formats": evidence.get("observed_formats", {}),
                "no_candidates": [s["path"] for s in suggestions["fields"] if not s["candidates"]
                                  and (options is None or s["path"] not in special)]}, 2
    if not draft_path.is_file() or not workbook.is_file():
        raise LPAError("Expected a fresh directory or a complete existing review")
    if read_json(draft_path) != draft or (args.source and read_json(out/"origins.json") != evidence["origins"]):
        raise LPAError("Repository, client, source shape, sample set, origins or bindings changed. Start a fresh review.")
    if not (out/"dependency-graph.json").is_file() or read_json(out/"dependency-graph.json") != analysis:
        raise LPAError("Dependency graph changed. Start a fresh review.")
    if plan and (read_json(out/"plan.json") != plan or file_hash(out/"workflow.diff") != evidence["diff_sha256"]):
        raise LPAError("Review plan or diff changed. Start a fresh review.")
    if "services" in evidence and read_json(out/"service-contract.json")!=declared_services:
        raise LPAError("Service evidence changed. Start a fresh review.")
    info, reviewed, audit = review_result(workbook, suggestions, draft, catalog)
    info["code_decision"] = reviewed["mapping_review"].get("code_decision", "NO_PLAN")
    info["can_apply"] = False
    if info["status"] == "ready" and (options is not None or len(samples)>1 or info["code_decision"] == "APPROVED"):
        from .runtime import Toolkit
        # Check the actual sample and assembled XML locally before authorizing any edit.
        toolkit = Toolkit(config_path)
        info["validated_samples"] = 0
        for number, sample in enumerate(samples, 1):
            try:
                xml, report = toolkit.build(sample, reviewed)
            except LPAError as exc:
                info.update(status="REVIEWED_NOT_READY", failed_sample=number, reason=str(exc))
                break
            info["sample_validation"] = report["status"]
            if xml is None or report["status"] != "local_checks_passed":
                info.update(status="REVIEWED_NOT_READY", failed_sample=number,
                            reason="Check sample-validation.json before applying code")
                info["missing_facts"] = [item["name"] for item in report.get("requirements",{}).get("unresolved_facts",[])]
                write_json(out/"sample-validation.json", report)
                break
            info["validated_samples"] += 1
        else:
            if info["code_decision"] == "APPROVED":
                review = reviewed["mapping_review"]
                from .review_panel import history
                events=history(out)
                if events:
                    if not keys:
                        raise LPAError("Staged decisions require trusted signing")
                    review["history_id"]=events[-1]["id"]
                review.update(approved_plan_id=plan["plan_id"], sample_validation=report["status"],
                              validated_samples=len(samples))
                review["approval_id"] = approval_id(reviewed)
                from .change_control import authorization
                signer = authorization(reviewed, keys, prepare=True)
                if signer is None:
                    info.update(status="SIGNATURE_REQUIRED", request=str(out/"approval-request.json"),
                                next="Verify the change, sign the exact file externally and save approval.sig here.")
                else:
                    info.update(can_apply=not verifier, approval_id=review["approval_id"], verification=signer)
                    if verifier:
                        info.update(build_required=True, next="Export repo-trial and obtain signed build results before apply.")
        if info["status"] != "ready":
            reviewed["mapping_review"]["client_approved"] = False
            reviewed["mapping_review"].pop("approval_id", None)
    info["dashboard"] = str(out/"dashboard.html")
    dashboard(out,suggestions,reviewed,audit,info)
    write_json(out/"audit-after.json", audit)
    write_json(out/"review-state.json", info)
    if info["status"] != "ready":
        write_json(out/"reviewed-draft.json", reviewed)
        return info, 2
    write_json(out/"approved.json", reviewed)
    return {**info, "approved_profile": str(out/"approved.json")}, 0
