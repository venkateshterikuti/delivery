"""Local review identities. Digests detect stale artifacts, not reviewer identity."""
from .common import LPAError, digest, file_hash
from .discovery import discover
from .requirements_policy import POLICY_VERSION


def shape(data):
    return {r["path"]: r["types"] for r in discover(data)["fields"]}


def internal_sources(profile):
    """Derive structural paths from the same pointers used for link generation."""
    paths = {}
    graph = profile.get("application_graph")
    if graph:
        from .applicants import check_graph
        from .mapping import resolve
        check_graph(graph, resolve)
        borrower = graph["borrowers"] + "/*"
        for parent, key in [(borrower, "borrower_id"),
                            (borrower + graph["employers"][1:] + "/*", "employer_id"),
                            (borrower + graph["incomes"][1:] + "/*", "income_employer_id")]:
            paths[parent + graph[key][1:]] = "relationship"
        for group in graph["ownership"]:
            paths[group["source"] + "/*" + group["owners"][1:] + "/*"] = "relationship"
    for role, pointer in profile.get("lifecycle_sources", {}).items():
        if (role not in {"application_id", "submission_id", "resubmission"}
                or not isinstance(pointer, str) or not pointer.startswith("$/") or pointer in paths):
            raise LPAError("Use distinct application lifecycle pointers")
        paths[pointer] = "lifecycle"
    from .conversions import inputs
    for pointer in inputs(profile.get("generation",profile).get("transforms",{})):
        if pointer in paths and paths[pointer]!="operand":
            raise LPAError("Calculation operands cannot replace structural identifiers")
        paths[pointer]="operand"
    return paths


def review_id(suggestions, profile):
    return digest({"version": 2, "policy": POLICY_VERSION, "profile": profile,
                   "catalog": suggestions["catalog_id"], "shape": suggestions.get("shape"),
                   "fields": [{k: v for k, v in row.items() if k != "observations"}
                              for row in suggestions["fields"]]})


def approval_id(profile):
    review = profile["mapping_review"]
    return digest({**profile, "mapping_review": {k: v for k, v in review.items() if k != "approval_id"}})


def require_approval(profile, data=None, *, client=False):
    # Only isolated fixture workflows may operate without a workbook.
    if profile.get("synthetic") is True:
        if (not client and "mapping_review" not in profile and "onboarding" not in profile
                and profile.get("client_id") in {"pilot-synthetic", "synthetic-example-only"}):
            return
        raise LPAError("Synthetic profiles cannot authorize client operations")
    review = profile.get("mapping_review") or {}
    decisions = profile.get("reviewed_sources") or {}
    if (review.get("client_approved") is not True or review.get("spreadsheet_status") != "APPROVED"
            or review.get("status") != "completed" or review.get("audit_status") != "pass"
            or not review.get("reviewer") or not review.get("review_id")
            or review.get("policy_version") != POLICY_VERSION or not decisions
            or not review.get("shape") or review.get("approval_id") != approval_id(profile)):
        raise LPAError("Current explicit client approval is required. Reopen the mapping review.")
    try:
        unchanged = file_hash(review["workbook_path"]) == review["workbook_sha256"]
    except (KeyError, OSError):
        unchanged = False
    if not unchanged:
        raise LPAError("Client approval workbook changed or is unavailable. Import the review again.")
    if profile.get("generation"):
        from pathlib import Path
        preview = Path(review["workbook_path"]).with_name("binding-preview.json")
        if not preview.is_file() or file_hash(preview) != review.get("binding_sha256"):
            raise LPAError("Generated binding preview changed. Obtain client approval again.")
    if review.get("history_id"):
        from pathlib import Path
        from .review_panel import history
        events=history(Path(review["workbook_path"]).parent)
        if not events or events[-1]["id"]!=review["history_id"]:
            raise LPAError("Signed review history changed")
    if data is not None:
        from pathlib import Path
        from .service_lineage import contract_current
        directory = Path(review["workbook_path"]).parent
        if (directory/"rollback.json").exists():
            raise LPAError("Client change was rolled back. Start a new review.")
        if not contract_current(profile):
            raise LPAError("Service contract changed. Obtain client approval again.")
        # Stored resubmission identifiers are supplied by the runtime, not the source application.
        current = shape({k: v for k, v in data.items() if k != "__lpa"})
        allowed = review["shape"]
        for path, kinds in current.items():
            if path not in allowed or not set(kinds).issubset(allowed[path]):
                raise LPAError("Application paths or types changed since client approval")
        for path, item in decisions.items():
            if path in current or item["decision"] == "exclude":
                continue
            if path in review["required_paths"]:
                raise LPAError("Required source path missing since client approval")
