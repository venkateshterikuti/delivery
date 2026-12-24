"""Assemble a reviewable client delivery from local inputs and executable checks."""
from pathlib import Path
import hashlib

from .assistance import coverage, mapping_audit, suggest_mappings
from .common import LPAError, digest, file_hash, write_bytes, write_json
from .discovery import discover
from .mapping import check_profile, render_request
from .responses import analyze_response
from .upgrade import compare_catalogs
from .xml_tools import validate_request


def build_handoff(data, profile, catalog, ruleset, schema, out, reference,
                  responses=(), baseline=None, response_schema=None, feedback_reference=None,
                  response_field_reference=None):
    out = Path(out)
    if out.exists():
        raise LPAError("Handoff output must be a fresh directory; previous deliveries are preserved")
    suggestions = suggest_mappings(data, catalog)
    artifacts = {"discovery.json": discover(data), "profile.json": profile,
                 "mapping-audit.json": mapping_audit(suggestions, profile, catalog),
                 "coverage.json": coverage(catalog, ruleset, profile)}
    xml = None
    try:
        artifacts["profile-check.json"] = check_profile(profile, catalog)
        candidate = render_request(data, profile, catalog)
        report = validate_request(candidate, schema, catalog, ruleset, profile.get("validation_context"))
        report["evidence"] = {"input_sha256": digest(data), "profile_sha256": digest(profile),
                              "xml_sha256": hashlib.sha256(candidate).hexdigest()}
        report["request_written"] = report["status"] == "local_checks_passed"
        if report["request_written"]:
            xml = candidate
    except LPAError as error:
        artifacts["profile-check.json"] = {"status": "blocked", "reason": str(error)}
        report = {"status": "blocked", "reason": str(error), "request_written": False, "submission_ready": False}
    artifacts["validation.json"] = report
    for index, (data_bytes, status) in enumerate(responses, 1):
        artifacts[f"responses/response-{index}.json"] = analyze_response(data_bytes, reference, status, schema=response_schema,
            feedback_reference=feedback_reference, response_field_reference=response_field_reference)
    response_review = any(value.get("interpretation_status") == "review_required" for value in artifacts.values())
    mapping_review = artifacts["mapping-audit.json"]["status"] != "pass"
    overall_status = "review_required" if xml is not None and (response_review or mapping_review) else report["status"]
    if baseline is not None:
        # The supplied profile here belongs to the target; baseline mapping impact is a separate upgrade workflow.
        artifacts["specification-changes.json"] = compare_catalogs(baseline, catalog)
    out.mkdir(parents=True, mode=0o700, exist_ok=False)
    for path, content in artifacts.items():
        write_json(out / path, content)
    if xml is not None:
        write_bytes(out / "request.xml", xml)
    body = ["# LPA client integration handoff", "",
            f"Request generation: **{report['status']}**. All request field contracts are evaluated; service acceptance is not established.", "",
            "This delivery was produced from local data and local specifications. It performs no FM API calls.", "",
            "- [Saved mapping decisions](profile.json)", "- [Profile checks](profile-check.json)",
            "- [Observed client structure](discovery.json)", "- [Mapping audit](mapping-audit.json)", "- [Validation results](validation.json)",
            "- [Field and rule coverage](coverage.json)"]
    if xml is not None:
        body += ["- [Generated request XML](request.xml) — contains the supplied mapped values."]
    body += [f"- [Saved response {i} analysis](responses/response-{i}.json)" for i in range(1, len(responses) + 1)]
    if baseline is not None:
        body += ["- [Specification changes](specification-changes.json)"]
    body += ["", "## Required review", "",
             "Confirm the client product scope and semantic mapping decisions. Read coverage.json for every field, including unmapped conditional requirements. Resolve every failed check and external-context review; local checks do not establish service acceptance.", "",
             "Saved response analysis distinguishes processing completion from underwriting results. Consult each report for schema status; unknown feedback codes remain explicit.", "",
             "Preserve this delivery and its manifest when reviewing the next specification release. The manifest detects file changes; it is not a publisher signature.", ""]
    write_bytes(out / "README.md", "\n".join(body).encode())
    manifest = {"handoff_format": 1, "catalog_id": catalog["catalog_id"],
                "status": overall_status, "ruleset_sha256": digest(ruleset),
                "profile_sha256": digest(profile), "input_sha256": digest(data),
                "request_written": xml is not None, "submission_ready": False,
                "files": [{"path": str(p.relative_to(out)), "sha256": file_hash(p)}
                          for p in sorted(out.rglob("*")) if p.is_file()]}
    write_json(out / "manifest.json", manifest)
    return {"status": overall_status, "output": str(out), "request_written": xml is not None,
            "submission_ready": False, "artifact_count": len(manifest["files"]) + 1}
