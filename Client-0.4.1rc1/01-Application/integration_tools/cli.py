import argparse
import hashlib
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

from lxml import etree

from .catalog import build_catalog, query
from .common import LPAError, digest, read_json, write_bytes, write_json
from .discovery import discover
from .mapping import check_profile, init_profile, render_request
from .upgrade import compare_catalogs
from .xml_tools import compile_schema, compile_response_schema, inspect_response, validate_request, secure_parse
from .responses import analyze_response, error_lookup
from .transactions import replay
from .assistance import suggest_mappings, mapping_audit, coverage, auto_map_profile, confirm_mapping
from .packaged_resources import resource_path
from .input_pack import resolve_adjacent_input_pack
from .provenance import build_provenance, provenance_path
from .gaps import (gap_rows, export_gap_workbook, import_gap_workbook,
                   export_review_workbook)
from .schema_audit import audit_catalog
from .handoff import build_handoff
from .codegen import generate_client, TEMPLATES
from .vendors import query_vendors
from .repository import inspect_repository, plan_changes, apply_changes, application_language, workflow_change
from .feedback import export_feedback
from .doctor import check_setup
from .approval import require_approval
from .change_control import reviewer_policy
from .onboarding import onboard, review_result, check_repository_approval


def protect_inputs(outputs, inputs):
    protected = {Path(p).resolve() for p in inputs if p is not None}
    destinations = [Path(p).resolve() for p in outputs if p is not None]
    if len(set(destinations)) != len(destinations) or protected.intersection(destinations):
        raise LPAError("Output files must be distinct from all inputs and each other")


def parser():
    p = argparse.ArgumentParser(description="Offline LPA integration toolkit. No API calls are made.")
    p.add_argument("--config", default="lpa-project.json", help="Paths resolve relative to this config")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor", help="Check local specification files and identities; no service access")
    sub.add_parser("catalog-build", help="Extract native workbook evidence and schema fingerprints")
    sa = sub.add_parser("audit-schema", help="Reconcile catalog field contracts with the local request XSD pack")
    sa.add_argument("--out", required=True)
    sub.add_parser("assessment-submit", aliases=["cte-run"], help="Disabled in this offline copy")
    ae = sub.add_parser("audit-export", help="Export a redacted audit report from local transaction state")
    ae.add_argument("--state", required=True)
    ae.add_argument("--loan-key", required=True)
    ae.add_argument("--out", required=True)
    ae.add_argument("--operation-id")
    q = sub.add_parser("catalog-query", help="Find fields by UID, name, context or path")
    q.add_argument("search")
    q.add_argument("--limit", type=int, default=20)
    d = sub.add_parser("profile-discover", aliases=["discover"], help="Inventory JSON sample structure; values are omitted")
    d.add_argument("input")
    d.add_argument("--out", required=True)
    pi = sub.add_parser("profile-init")
    pi.add_argument("client_id")
    pi.add_argument("--out", required=True)
    pc = sub.add_parser("profile-check")
    pc.add_argument("profile")
    b = sub.add_parser("request-build", help="Render reviewed mappings and run implemented validation")
    b.add_argument("input")
    b.add_argument("--profile", required=True)
    b.add_argument("--out", required=True)
    b.add_argument("--report", required=True)
    b.add_argument("--context", help="Reviewed per-request facts; overrides profile.validation_context")
    b.add_argument("--context-out", help="Fresh unanswered review template for the rendered request")
    v = sub.add_parser("request-validate", aliases=["validate"])
    v.add_argument("input")
    v.add_argument("--context", help="Reviewed external requirement facts in a local JSON file")
    v.add_argument("--out", required=True)
    ct = sub.add_parser("context-template", help="List unresolved external facts for a saved XML request; no assumed answers")
    ct.add_argument("input")
    ct.add_argument("--out", required=True)
    r = sub.add_parser("response-inspect", help="Structural inventory only; use response-analyze for validation")
    r.add_argument("input")
    r.add_argument("--out", required=True)
    r.add_argument("--include-values", action="store_true", help="Include response values in local output")
    ra = sub.add_parser("response-parse", aliases=["response-analyze"], help="Interpret a saved response; no service access")
    ra.add_argument("input")
    ra.add_argument("--http-status", type=int, default=200)
    ra.add_argument("--include-values", action="store_true")
    ra.add_argument("--out", required=True)
    er = sub.add_parser("error-explain", help="Explain a code from the partial local error reference")
    er.add_argument("code")
    ve = sub.add_parser("vendor-query", help="Look up recorded CRC/affiliate codes; effective dates need review")
    ve.add_argument("search")
    tr = sub.add_parser("transaction-replay", help="Replay local response fixtures without network or waiting")
    tr.add_argument("input")
    tr.add_argument("--include-values", action="store_true")
    tr.add_argument("--out", required=True)
    ms = sub.add_parser("map-suggest", help="Rank unreviewed field candidates; never confirm a mapping")
    ms.add_argument("input")
    ms.add_argument("--limit", type=int, default=5)
    ms.add_argument("--out", required=True)
    ob = sub.add_parser("onboard", help="Inspect, draft and resume an offline client mapping review")
    ob.add_argument("repository")
    ob.add_argument("--workflow-method", help="Select one exact candidate function, for example Intake.RetailAsync")
    for option in ("workflow-file", "input", "client-id", "out"):
        ob.add_argument("--" + option)
    ob.add_argument("--plan", help="Review an existing native plan instead of discovering a handoff")
    options = ob.add_mutually_exclusive_group()
    options.add_argument("--profile", help="Existing client binding draft")
    options.add_argument("--binding-options", help="Generate bindings using client scope, transformations and reviewed facts")
    ob.add_argument("--glossary", help="Client terminology by observed workflow pointer")
    ob.add_argument("--sample", action="append", default=[], help="Additional normalized application. Repeat for multiple samples.")
    ob.add_argument("--observe-source", action="append", default=[], help="Upstream observation for each normalized sample in order. Review hints only.")
    ob.add_argument("--source", help="Optional raw application sample before normalization")
    ob.add_argument("--learn-review",action="append",default=[],help="Verified same-client approval for advisory history. Repeat for distinct sessions.")
    ob.add_argument("--capture-plan",action="store_true",help="Propose a local capture hook at one explicitly confirmed assembly site")
    ob.add_argument("--baseline-review",help="Compare with a prior approved review during a fresh onboarding")
    rs=sub.add_parser("review-stage",help="Stage dashboard decisions for a trusted reviewer. No apply permission.")
    rs.add_argument("--review-dir",required=True)
    rs.add_argument("--decisions",required=True)
    bench=sub.add_parser("mapping-benchmark",help="Measure draft accuracy and abstentions on labeled client exports")
    bench.add_argument("--dataset",required=True)
    bench.add_argument("--out",required=True)
    fit=sub.add_parser("confidence-fit",help="Fit and evaluate offline mapping reliability against separate labeled clients")
    fit.add_argument("--client-id",help="Scope this calibration report to one client. Required for onboarding.")
    fit.add_argument("--dataset",required=True)
    fit.add_argument("--out",required=True)
    ob.add_argument("--calibration",help="Validated confidence-fit report for review only")
    ob.add_argument("--service-map", help="Local JSON of declared service field boundaries")
    ob.add_argument("--origins", help="Map each normalized path to a list of raw source paths")
    ma = sub.add_parser("map-auto", help="Draft high-confidence unambiguous mappings for review")
    ma.add_argument("input")
    ma.add_argument("client_id")
    ma.add_argument("--min-confidence", type=int, default=80)
    ma.add_argument("--out", required=True)
    mc = sub.add_parser("map-confirm", help="Confirm a named mapping with a human-supplied rationale")
    mc.add_argument("profile")
    mc.add_argument("name")
    mc.add_argument("--reason", required=True)
    mc.add_argument("--out", required=True)
    for name, help_text in (
        ("map-gaps-export", "Export unmapped or low-confidence fields to Excel"),
        ("map-gaps-import", "Read answered gaps as confirmed mappings"),
        ("map-audit", "Report source mapping completeness and confirmation status"),
        ("map-review-export", "Export one Excel workbook for all mapping decisions"),
        ("map-review-import", "Import the completed mapping review workbook"),
        ("api-review-gate", "Create or resume a local Excel review without service access"),
    ):
        command = sub.add_parser(name, help=help_text)
        command.add_argument("input")
        command.add_argument("--profile", required=True)
        command.add_argument("--limit", type=int, default=5)
        if name.endswith("-import"):
            command.add_argument("--answers", required=True)
        if name == "api-review-gate":
            command.add_argument("--workbook", required=True)
            command.add_argument("--out-profile", required=True)
        else:
            command.add_argument("--out", required=True)
    rapp = sub.add_parser("map-review-approve", help="Verify an imported approval or mark a profile rejected")
    rapp.add_argument("profile")
    rapp.add_argument("--answer", required=True, choices=("yes", "no"))
    rapp.add_argument("--out", required=True)
    cv = sub.add_parser("coverage", help="Report mapped fields and explicitly implemented rule coverage")
    cv.add_argument("--profile")
    cv.add_argument("--out", required=True)
    ho = sub.add_parser("handoff", help="Build a client delivery: profile, request, validation and coverage")
    ho.add_argument("input")
    ho.add_argument("--profile", required=True)
    ho.add_argument("--response", action="append", default=[], help="Saved response XML; may be repeated")
    ho.add_argument("--baseline", help="Optional earlier catalog for global change review")
    ho.add_argument("--out", required=True, help="Fresh output directory")
    cg = sub.add_parser("client-generate", help="Generate a local CLI bridge in the application language")
    cg.add_argument("--native", action="store_true", help="Generate approved offline Java or .NET field projection")
    cg.add_argument("--repository")
    cg.add_argument("--workflow-file")
    cg.add_argument("--language", type=lambda s: "csharp" if s.lower() in ("dotnet", ".net", "c#") else s.lower(), choices=tuple(TEMPLATES), help="Use csharp, dotnet, .NET or C# for a .NET bridge")
    cg.add_argument("--profile", required=True)
    cg.add_argument("--out", required=True)
    u = sub.add_parser("upgrade")
    u.add_argument("--baseline", required=True)
    u.add_argument("--target", required=True)
    u.add_argument("--profile")
    u.add_argument("--out", required=True)
    rc = sub.add_parser("repo-compare", help="Detect repository and sample changes against an approved session")
    rc.add_argument("repository")
    rc.add_argument("--review-dir",required=True)
    rc.add_argument("--receipt",help="Custom apply receipt")
    rc.add_argument("--input",action="append",default=[],help="Normalized sample to replay offline. Repeat as needed.")
    ri = sub.add_parser("repo-inspect", help="Inventory a client repository without executing its code")
    ri.add_argument("repository")
    ri.add_argument("--out", required=True)
    rp = sub.add_parser("repo-plan", help="Prepare hash-checked file changes and a readable diff")
    rp.add_argument("repository")
    rp.add_argument("--workflow-file")
    wp = sub.add_parser("workflow-plan", help="Plan a native call to an existing application adapter")
    wp.add_argument("repository")
    for option in ("workflow-file", "replace-line", "application", "submit", "out"):
        wp.add_argument("--" + option, required=True)
    rp.add_argument("--changes", required=True, help="JSON array of path/content changes")
    rp.add_argument("--out", required=True)
    trial = sub.add_parser("repo-trial", help="Export approved baseline and candidate sources for offline client testing")
    trial.add_argument("repository")
    trial.add_argument("--review-dir", required=True)
    trial.add_argument("--out", required=True)
    trial.add_argument("--check", action="store_true", help="Verify an existing clean trial against this approval")
    tests = sub.add_parser("repo-test",help="Run generated contract checks on approved offline capture pairs")
    tests.add_argument("repository")
    tests.add_argument("--review-dir",required=True)
    tests.add_argument("--trial",required=True)
    tests.add_argument("--native-inputs", help="Write private canonical test arrays into a fresh external folder")
    tests.add_argument("--pair",nargs=2,metavar=("BASELINE","CAPTURE"),action="append",required=True)
    rb = sub.add_parser("repo-rollback", help="Preview exact reversal, or confirm with the original plan ID")
    rb.add_argument("repository")
    rb.add_argument("--review-dir", required=True)
    rb.add_argument("--receipt", help="Custom apply receipt when repo-apply used --out")
    rb.add_argument("--confirm", help="Original plan ID, omitted for a read-only preview")
    ap = sub.add_parser("repo-apply", help="Apply reviewed changes; reject intervening edits")
    ap.add_argument("repository")
    ap.add_argument("--plan")
    ap.add_argument("--review-dir", help="Use plan.json and approved.json from this onboarding session")
    ap.add_argument("--profile", help="Approved profile from onboard")
    ap.add_argument("--out", help="Fresh receipt file, defaults to REVIEW_DIR/receipt.json")
    mr = sub.add_parser("mock-run", help="Build, submit, poll and persist against an in-process mock")
    mr.add_argument("input")
    mr.add_argument("--profile", required=True)
    mr.add_argument("--scenario", default="happy")
    mr.add_argument("--resubmit", action="store_true")
    mr.add_argument("--out", required=True)
    demo = sub.add_parser("demo", help="Integrate a reference application and run the full mock suite")
    demo.add_argument("--out", required=True)
    fe = sub.add_parser("feedback-export", help="Export allowlisted client-runtime diagnostics without payloads")
    fe.add_argument("input")
    fe.add_argument("--out", required=True)
    return p


def run(args):
    aliases = {"profile-discover": "discover", "request-validate": "validate", "response-parse": "response-analyze"}
    args.command = aliases.get(args.command, args.command)
    if args.command in ("assessment-submit", "cte-run"):
        raise LPAError("Live access is disabled. Use mock-run with a synthetic example.")
    if args.command == "audit-export":
        from .client import AssessmentClient
        from .state import StateStore
        protect_inputs([args.out], [args.state])
        report = AssessmentClient.__new__(AssessmentClient)
        report.store = StateStore(args.state)
        write_json(args.out, report.audit_report(args.loan_key, args.operation_id))
        return {"status": "written", "output": args.out}, 0
    if args.command == "doctor":
        result = check_setup(args.config)
        return result, 0 if result["offline_inputs_verified"] else 2
    if args.command == "onboard" and not args.input:
        from .workflow_discovery import scan
        if args.glossary or args.learn_review or args.calibration or args.baseline_review or args.profile or args.binding_options or args.sample or args.observe_source or args.source or args.origins or args.plan or args.out:
            raise LPAError("Use onboard REPOSITORY to scan or supply --input and --out to start a review")
        inventory = inspect_repository(args.repository)
        report = scan(args.repository, args.workflow_file, inventory, method=args.workflow_method)
        if args.capture_plan:
            from .capture_plan import propose, verification_example
            proposal = propose(args, report, inventory)
            report["capture_preview"] = {"verification_example":verification_example(report["assembly"]),
                                         "diff":proposal["diff"], "can_apply":False, "plan_id":proposal["plan_id"]}
            return report, 0
        if args.service_map and report["selected"]:
            from .service_lineage import trace_services
            report["evidence"]["services"] = trace_services(inventory,report["evidence"],read_json(args.service_map))
            from .dependency_graph import graph
            report["evidence"]["graph"] = graph(inventory,report["selected"],report["evidence"]["services"])
        from .local_model import related_modules
        report["evidence"]["model_modules"] = related_modules(inventory,report["selected"],report["evidence"]["graph"])
        return report, 0 if report["selected"] else 2
    if args.command == "repo-apply" and args.review_dir:
        if args.profile or args.plan:
            raise LPAError("Choose --review-dir or explicit --profile and --plan")
        session = Path(args.review_dir)
        args.plan, args.profile = session/"plan.json", session/"approved.json"
        args.out = args.out or session/"receipt.json"
    if args.command in ("repo-inspect", "repo-plan", "workflow-plan", "repo-apply", "client-generate"):
        if args.repository and args.out and Path(args.out).resolve().is_relative_to(Path(args.repository).resolve()):
            raise LPAError("Store reports, plans, receipts and standalone bridges outside the client repository")
    if args.command in ("repo-inspect", "repo-plan", "workflow-plan"):
        if Path(args.out).exists():
            raise LPAError("Repository reports and plans require fresh output files")
        if args.command == "repo-inspect":
            result = inspect_repository(args.repository)
        elif args.command == "repo-plan":
            protect_inputs([args.out], [args.changes])
            result = plan_changes(args.repository, read_json(args.changes), args.workflow_file)
        elif args.command == "workflow-plan":
            change = workflow_change(args.repository, args.workflow_file, args.replace_line,
                                     args.application, args.submit)
            result = plan_changes(args.repository, [change], args.workflow_file)
        write_json(args.out, result)
        return {"status": result.get("status", "written"), "output": args.out}, 0
    if args.command == "feedback-export":
        protect_inputs([args.out], [args.input])
        write_json(args.out, export_feedback(read_json(args.input)))
        return {"status": "written", "output": args.out, "payloads_included": False}, 0
    if args.command == "discover":
        protect_inputs([args.out], [args.input])
        result = discover(read_json(args.input))
        write_json(args.out, result)
        return {"status": "written", "fields": len(result["fields"]), "output": args.out}, 0
    if args.command == "response-inspect":
        protect_inputs([args.out], [args.input])
        result = inspect_response(Path(args.input).read_bytes(), args.include_values)
        write_json(args.out, result)
        return {"status": "inspection_only", "schema_status": "unavailable", "output": args.out}, 0
    if args.command == "upgrade":
        protect_inputs([args.out], [args.baseline, args.target, args.profile])
        result = compare_catalogs(read_json(args.baseline), read_json(args.target),
                                  read_json(args.profile) if args.profile else None)
        write_json(args.out, result)
        return {"status": result["status"], "changes": len(result["changes"]), "output": args.out}, 0
    config_path = Path(args.config).resolve()
    if not config_path.exists() and args.config == "lpa-project.json":
        config_path = resource_path("runtime-config.json")
    config = resolve_adjacent_input_pack(config_path, read_json(config_path))

    def local(key):
        return config_path.parent / config[key]

    protected = [config_path, local("workbook"), *local("schema_root").rglob("*.xsd")]
    if config.get("rules"):
        protected.append(local("rules"))
    if config.get("error_reference"):
        protected.append(local("error_reference"))
    if config.get("credit_vendor_reference"):
        protected.append(local("credit_vendor_reference"))
    for key in ("feedback_reference", "response_field_reference"):
        if config.get(key):
            protected.append(local(key))
    if config.get("response_schema_root"):
        protected.extend(local("response_schema_root").rglob("*"))

    def response_schema():
        return compile_response_schema(local("response_schema_root"), local("response_schema_manifest"),
                                       config["response_schema_id"])

    if args.command == "vendor-query":
        return query_vendors(read_json(local("credit_vendor_reference")), args.search), 0
    if args.command == "catalog-build":
        protect_inputs([local("catalog")], protected)
    else:
        protected.append(local("catalog"))
        protect_inputs([getattr(args, "out", None), getattr(args, "report", None),getattr(args,'context_out',None)], protected)

    if args.command in ("mock-run", "demo"):
        from .runtime import Toolkit
        from .workflows import run_mock, run_demo
        toolkit = Toolkit(config_path)
        if args.command == "demo":
            return run_demo(toolkit, args.out), 0
        result = run_mock(toolkit, read_json(args.profile), read_json(args.input), args.out,
                          args.scenario, args.resubmit)
        return result, 0 if result["status"] == "completed" else 2

    if args.command in ("response-analyze", "transaction-replay", "error-explain"):
        reference = read_json(local("error_reference"))
        if args.command == "error-explain":
            return {"code": args.code, **error_lookup(reference, args.code)}, 0
        protect_inputs([args.out], [args.input])
        feedback_reference = read_json(local("feedback_reference")) if config.get("feedback_reference") else None
        if args.command == "response-analyze":
            result = analyze_response(Path(args.input).read_bytes(), reference, args.http_status, args.include_values,
                                      response_schema(), feedback_reference)
        else:
            scenario = read_json(args.input)
            directory = Path(args.input).resolve().parent
            protect_inputs([args.out], [directory / e["response"] for e in scenario.get("events", [])])
            result = replay(scenario, directory, reference, args.include_values, response_schema(), feedback_reference)
        result["response_schema_id"] = config["response_schema_id"]
        result["response_schema_basis"] = "reviewed_reconstruction_with_unchanged_native_dependencies"
        write_json(args.out, result)
        status = result.get("interpretation_status", result.get("status"))
        return {"status": status, "output": args.out, "network_calls": 0}, 0 if status in ("interpreted", "replayed") else 2

    if args.command == "catalog-build":
        result = build_catalog(local("workbook"), local("schema_root"), config["release"])
        write_json(local("catalog"), result)
        return {"status": "written", "catalog_id": result["catalog_id"],
                "fields": len(result["fields"]), "output": str(local("catalog"))}, 0
    catalog = read_json(local("catalog"))
    if args.command in {"onboard","repo-test","repo-trial","repo-apply","client-generate"}:
        from .reconciliation import verify_sources
        verify_sources(catalog,local("schema_root"),local("workbook"))
    from .trial import build_key, export_trial
    if args.command == "repo-test":
        from .runtime import Toolkit
        from .contract_tests import exercise
        checked=export_trial(args.repository,args.review_dir,args.trial,reviewer_policy(config),build_key(config),check=True)
        profile=read_json(Path(args.review_dir)/"approved.json")
        if profile["mapping_review"]["approval_id"]!=read_json(Path(args.trial)/"trial.json")["approval_id"]:
            raise LPAError("Trial approval changed")
        if any(Path(b).samefile(c) for b,c in args.pair):
            raise LPAError("Supply separate baseline and candidate captures")
        baseline, captures = [read_json(b) for b,_ in args.pair],[read_json(c) for _,c in args.pair]
        result=exercise(profile,Toolkit(config_path),baseline,captures)
        if args.native_inputs:
            target=Path(args.native_inputs).resolve()
            if (target.exists() or Path(args.native_inputs).is_symlink() or
                    any(target.is_relative_to(Path(p).resolve()) for p in (args.repository,args.trial,args.review_dir))):
                raise LPAError("Use a fresh external directory for sensitive capture arrays")
            target.mkdir(mode=0o700, parents=True)
            for name,items in (("baseline",baseline),("candidate",captures)):
                write_bytes(target/(name+".json"), json.dumps(items,sort_keys=True,ensure_ascii=False,
                            allow_nan=False,separators=(",",":")).encode())
            result["native_inputs"]=str(target)
        return {**result,"trial_id":checked["trial_id"]},0
    if args.command == "repo-trial":
        return export_trial(args.repository, args.review_dir, args.out, reviewer_policy(config), build_key(config), check=args.check), 0
    if args.command == "review-stage":
        from .review_panel import stage
        return stage(args.review_dir,read_json(args.decisions),reviewer_policy(config),catalog),0
    if args.command == "mapping-benchmark":
        from .mapping_benchmark import evaluate
        if Path(args.out).exists() or Path(args.out).is_symlink():
            raise LPAError("Use a fresh benchmark output file")
        result=evaluate(read_json(args.dataset),catalog,local("schema_root"))
        write_json(args.out,result)
        return result,0
    if args.command == "confidence-fit":
        from .calibration import train
        if Path(args.out).exists():
            raise LPAError("Use a fresh calibration output file")
        result=train(read_json(args.dataset),catalog,local("schema_root"),args.client_id)
        write_json(args.out,result)
        return result,0
    if args.command == "repo-compare":
        from .regression import compare
        from .runtime import Toolkit
        result = compare(args.repository,args.review_dir,reviewer_policy(config),Toolkit(config_path),
                         [read_json(p) for p in args.input],receipt=args.receipt)
        return result, 2 if result["differences"] else 0
    if args.command == "onboard":
        return onboard(args, catalog, config_path, local("schema_root"), reviewer_policy(config), build_key(config),local("workbook"))
    if args.command == "repo-rollback":
        from .repository import rollback_changes
        return rollback_changes(args.repository, args.review_dir, args.confirm, keys=reviewer_policy(config),
                                receipt_path=args.receipt), 0
    if args.command == "repo-apply":
        if not args.profile or not args.plan or not args.out or Path(args.out).exists():
            raise LPAError("Repository changes require an approved onboarding profile and a fresh receipt")
        if not Path(args.profile).is_file() or not Path(args.plan).is_file():
            raise LPAError("Complete onboard with a client-approved mapping and code plan before applying")
        profile, plan = read_json(args.profile), read_json(args.plan)
        check_profile(profile, catalog)
        protect_inputs([args.out], [args.plan, args.profile, *[Path(args.repository) / e["path"] for e in plan["files"]]])
        result = apply_changes(args.repository, plan, profile, keys=reviewer_policy(config), output=args.out, verifier=build_key(config))
        return {"status": result["status"], "output": args.out}, 0
    if args.command == "audit-schema":
        from .reconciliation import corroborate
        result = audit_catalog(catalog, local("schema_root"))
        if result["resolutions"]:
            from .reconciliation import verify_sources
            verify_sources(catalog,local("schema_root"),local("workbook"))
            result["supporting_rows"] = corroborate(catalog,local("workbook"),result["resolutions"])
        write_json(args.out, result)
        return {"status": result["status"], "finding_count": result["finding_count"],
                "output": args.out}, 0 if result["status"] == "pass" else 2
    if args.command == "client-generate":
        if not args.repository and (args.workflow_file or not args.language):
            raise LPAError("Provide --repository or select a standalone scaffold with --language")
        language = application_language(args.repository, args.workflow_file) if args.repository else args.language
        if args.language and args.language != language:
            raise LPAError("Requested language differs from the application workflow")
        profile = read_json(args.profile)
        keys = reviewer_policy(config)
        if build_key(config) != profile.get("onboarding",{}).get("build_verifier"):
            raise LPAError("Build verifier changed. Start a new review")
        if args.native:
            from .native import generate_native
            return generate_native(language, profile, catalog, args.out, args.repository, args.workflow_file, keys), 0
        if args.repository:
            check_repository_approval(profile, args.repository, args.workflow_file)
        return generate_client(language, profile, catalog, args.out, keys=keys, repository=args.repository,
                               workflow_file=args.workflow_file), 0
    if args.command == "map-suggest":
        protect_inputs([args.out], [args.input])
        result = suggest_mappings(read_json(args.input), catalog, args.limit)
        write_json(args.out, result)
        return {"status": "review_required", "auto_confirmed": 0, "output": args.out}, 0
    if args.command == "map-auto":
        protect_inputs([args.out], [args.input])
        result = auto_map_profile(read_json(args.input), catalog, args.client_id, args.min_confidence)
        write_json(args.out, result["profile"])
        return {"status": "review_required", "auto_mapped": result["auto_mapped"],
                "unresolved_fields": result["unresolved_fields"], "output": args.out}, 0
    if args.command == "map-confirm":
        protect_inputs([args.out], [args.profile])
        updated = confirm_mapping(read_json(args.profile), args.name, args.reason)
        write_json(args.out, updated)
        return {"status": "confirmed", "name": args.name, "output": args.out}, 0
    if args.command == "map-gaps-export":
        protect_inputs([args.out], [args.input, args.profile])
        suggestions = suggest_mappings(read_json(args.input), catalog, args.limit)
        rows = gap_rows(suggestions, read_json(args.profile))
        result = export_gap_workbook(rows, args.out)
        return {"status": "review_required", **result}, 0
    if args.command == "map-gaps-import":
        protect_inputs([args.out], [args.input, args.profile, args.answers])
        suggestions = suggest_mappings(read_json(args.input), catalog, args.limit)
        result = import_gap_workbook(args.answers, suggestions, read_json(args.profile), catalog)
        write_json(args.out, result["profile"])
        return {"status": "review_required", "applied": result["applied"], "rejected": result["rejected"],
                "output": args.out}, 0
    if args.command == "api-review-gate":
        workbook = config_path.parent / args.workbook
        protect_inputs([args.out_profile, workbook], [args.input, args.profile, *protected])
        source_data = read_json(args.input)
        base_profile = read_json(args.profile)
        mappings = base_profile.get("mappings", {})
        confirmed_profile = (
            base_profile.get("scope", {}).get("status") == "confirmed"
            and base_profile.get("structural_review", {}).get("status") == "confirmed"
            and base_profile.get("template") is not None
            and all(mapping.get("status") == "confirmed" for mapping in mappings.values())
        )
        evidence_backed_draft = any(
            mapping.get("status") == "unreviewed" and mapping.get("reason")
            and mapping.get("code_locations") for mapping in mappings.values()
        )
        if not mappings or (base_profile.get("draft_build", {}).get("source") == "api-review-gate"
                            or not (confirmed_profile or evidence_backed_draft)):
            raise LPAError("API review requires an existing confirmed profile with confirmed scope, "
                           "structure and template, or a repository-derived draft with at least one "
                           "evidence-backed unreviewed mapping (reason and code_locations). "
                           "Inspect the current client models, transformer, fixtures and catalog first.")
        suggestions = suggest_mappings(source_data, catalog, args.limit)
        if not workbook.exists():
            workbook.parent.mkdir(parents=True, exist_ok=True)
            export_review_workbook(suggestions, base_profile, workbook, catalog)
            return {"status": "PENDING_REVIEW", "action": "client_edit_in_place", "workbook": str(workbook),
                    "draft_created": False, "profile": str(Path(args.profile).resolve())}, 2
        if base_profile.get("onboarding"):
            raise LPAError("Resume this repository-bound review with onboard")
        info, reviewed, audit = review_result(workbook, suggestions, base_profile, catalog)
        if info["status"] != "ready":
            return info, 2
        write_json(args.out_profile, reviewed)
        return {**info, "approved_profile": args.out_profile}, 0
    if args.command == "map-review-approve":
        protect_inputs([args.out], [args.profile])
        profile = read_json(args.profile)
        if args.answer == "yes":
            require_approval(profile, client=True)
            check_profile(profile, catalog)
        else:
            profile["mapping_review"] = {"status": "rejected", "client_approved": False}
        write_json(args.out, profile)
        return {"status": "approved" if args.answer == "yes" else "stopped", "output": args.out}, 0
    if args.command == "map-review-export":
        output = (config_path.parent / args.out).resolve()
        protect_inputs([output], [args.input, args.profile, *protected])
        if output.exists():
            raise LPAError("Use a fresh workbook path to preserve client decisions")
        suggestions = suggest_mappings(read_json(args.input), catalog, args.limit)
        result = export_review_workbook(suggestions, read_json(args.profile), output, catalog)
        return {"status": "review_required", **result}, 0
    if args.command == "map-review-import":
        protect_inputs([args.out], [args.input, args.profile, args.answers])
        suggestions = suggest_mappings(read_json(args.input), catalog, args.limit)
        profile = read_json(args.profile)
        if profile.get("onboarding"):
            raise LPAError("Resume this repository-bound review with onboard")
        info, reviewed, audit = review_result(args.answers, suggestions, profile, catalog)
        if info["status"] != "REJECTED":
            write_json(args.out, reviewed)
        return info, 0 if info["status"] == "ready" else 2
    if args.command == "map-audit":
        protect_inputs([args.out], [args.input, args.profile])
        suggestions = suggest_mappings(read_json(args.input), catalog, args.limit)
        result = mapping_audit(suggestions, read_json(args.profile), catalog)
        write_json(args.out, result)
        return {"status": result["status"], "review_status": result["review_status"],
                "unresolved_fields": result["source_field_counts"]["unresolved"],
                "reviewed_unbound": result["source_field_counts"]["reviewed_unbound"], "output": args.out}, 0
    if args.command == "coverage":
        protect_inputs([args.out], [args.profile])
        result = coverage(catalog, read_json(local("rules")), read_json(args.profile) if args.profile else None)
        write_json(args.out, result)
        return {"status": "field_contracts_reported", "rules": result["implemented_rule_count"], "output": args.out}, 0
    if args.command == "catalog-query":
        found = query(catalog, args.search)
        return {"matches": len(found), "fields": found[:max(0, args.limit)]}, 0
    if args.command == "profile-init":
        if Path(args.out).exists():
            raise LPAError("Profile already exists; use a new path to preserve saved decisions")
        write_json(args.out, init_profile(args.client_id, catalog))
        return {"status": "draft_created", "output": args.out}, 0
    if args.command == "profile-check":
        return check_profile(read_json(args.profile), catalog), 0
    if args.command == "context-template":
        from .requirements import context_template
        protect_inputs([args.out], [args.input])
        if Path(args.out).exists():
            raise LPAError('Context template requires a fresh output file to preserve reviewed decisions')
        result = context_template(secure_parse(Path(args.input).read_bytes()), catalog)
        write_json(args.out, result)
        return {'status':'review_required','unanswered_facts':len(result['facts']),'output':args.out}, 0
    schema = compile_schema(local("schema_root"), config["request_entry"], catalog)
    ruleset = read_json(local("rules")) if config.get("rules") else None
    if args.command == "handoff":
        result = build_handoff(read_json(args.input), read_json(args.profile), catalog, ruleset, schema,
                               args.out, read_json(local("error_reference")),
                               [(Path(p).read_bytes(), 200) for p in args.response],
                               read_json(args.baseline) if args.baseline else None, response_schema(),
                               read_json(local("feedback_reference")) if config.get("feedback_reference") else None,
                               read_json(local("response_field_reference")) if config.get("response_field_reference") else None)
        return result, 0 if result["status"] == "local_checks_passed" else 2
    evidence = {}
    context = None
    if args.command == "request-build":
        generated_provenance = provenance_path(args.out)
        protect_inputs([args.out, args.report, args.context_out, generated_provenance],
                       [args.input, args.profile, args.context, *protected])
        if generated_provenance.exists():
            raise LPAError("Request provenance requires a fresh output file")
        if args.context_out and Path(args.context_out).exists():
            raise LPAError('Context template requires a fresh output file')
        profile, data = read_json(args.profile), read_json(args.input)
        context = read_json(args.context) if args.context else profile.get("validation_context")
        xml = render_request(data, profile, catalog)
        if args.context_out:
            from .requirements import context_template
            write_json(args.context_out, context_template(secure_parse(xml),catalog,context))
        evidence = {"profile_sha256": digest(profile), "input_sha256": digest(data)}
    else:
        if Path(args.input).resolve() == Path(args.out).resolve():
            raise LPAError("Validation report must not overwrite XML input")
        xml = Path(args.input).read_bytes()
        if args.context:
            protect_inputs([args.out], [args.context])
            context = read_json(args.context)
    report = validate_request(xml, schema, catalog, ruleset, context)
    report["evidence"] = {**evidence, "xml_sha256": hashlib.sha256(xml).hexdigest()}
    passed = report["status"] == "local_checks_passed"
    if args.command == "request-build":
        if passed:
            write_bytes(args.out, xml)
            write_json(generated_provenance, build_provenance(
                input_data=data, profile=profile, xml=xml, context=context,
                toolkit_identity=digest({"catalog": catalog["catalog_id"], "rules": digest(ruleset)})))
            report["provenance_path"] = str(generated_provenance)
        report["request_written"] = passed
        write_json(args.report, report)
    else:
        write_json(args.out, report)
    return report, 0 if passed else 2


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        result, code = run(args)
    except LPAError as error:
        result, code = {"status": "error", "error": str(error)}, 2
    except (OSError, KeyError, TypeError, ValueError, etree.LxmlError, sqlite3.Error, subprocess.TimeoutExpired):
        # Parser/schema exception strings can expose source values or local file contents.
        result, code = {"status": "error", "error": "Invalid or unavailable input/configuration; check paths, formats and required keys."}, 2
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return code
