"""Read-only comparison against a previously approved client workflow."""
from pathlib import Path

from .approval import require_approval, shape
from .change_control import authorization, verify_receipt
from .common import LPAError, digest, read_json
from .repository import inspect_repository, _check_code_review, source_record


def sources(inventory):
    return {r["path"]:r["sha256"] for r in inventory["files"] if source_record(r)}


def compare(root, directory, keys, toolkit, samples=(), inventory=None, receipt=None):
    base = Path(directory).resolve()
    profile = read_json(base/"approved.json")
    require_approval(profile,client=True)
    plan = read_json(base/"plan.json")
    if _check_code_review(plan,profile).resolve()!=base or digest({k:v for k,v in plan.items() if k!="plan_id"})!=plan["plan_id"]:
        raise LPAError("Baseline plan or review directory differs from approved session")
    signer = authorization(profile,keys)
    old = profile["onboarding"]
    expected = sources(read_json(base/"repository.json"))
    if (digest(expected)!=old["repository"]["source_sha256"] or
            digest(str(Path(root).resolve()))!=old["repository"]["repository_id"]):
        raise LPAError("Baseline inventory or repository identity does not match the approval")
    applied = Path(receipt) if receipt else base/"receipt.json"
    mode = "reviewed"
    if applied.exists() or receipt:
        verify_receipt(applied,profile,plan,signer)
        mode = "applied"
        for row in plan["files"]:
            expected[row["path"]] = row["after_sha256"]
    inventory = inventory or inspect_repository(root)
    actual = sources(inventory)
    for r in inventory["files"]:
        if r["path"] in expected:
            actual[r["path"]]=r["sha256"]
    issues = []
    def flag(category, item, reason):
        issues.append([category,item,reason])
    from .service_lineage import contract_current, forms_current, glossary_current, observations_current
    valid_observations = observations_current(profile)
    if not valid_observations:
        flag("Observation","inputs","Upstream observations changed or missing")
    if not forms_current(profile):
        flag("Forms","references","Client form metadata changed or missing")
    if not glossary_current(profile):
        flag("Glossary","terms","Client glossary changed or missing")
    elif valid_observations and forms_current(profile) and not contract_current(profile):
        flag("Service","contract","Service contract changed or missing")
    if (base/"rollback.json").exists():
        flag("Approval","rollback","Session rolled back")
    if inventory["truncated"] or inventory["unreadable_sources"]:
        flag("Inventory","sources","Incomplete scan")
    if profile["catalog_id"] != toolkit.catalog["catalog_id"]:
        flag("Catalog","fingerprint","Reviewed catalog changed")
    for path in sorted(expected.keys()|actual.keys()):
        if expected.get(path)!=actual.get(path):
            flag("Source",path,"Added" if path not in expected else "Removed" if path not in actual else "Modified")
    baseline = old["shape"]
    checked = 0
    for index,data in enumerate(samples,1):
        if not isinstance(data,dict) or "__lpa" in data or "__relationships" in data:
            raise LPAError("Supply workflow objects without reserved identifiers")
        observed = shape(data)
        for path,kinds in sorted(observed.items()):
            if path not in baseline or not set(kinds).issubset(baseline[path]):
                flag(f"Sample {index}",path,"New field" if path not in baseline else "Type changed")
        for path in sorted(set(profile["mapping_review"]["required_paths"])-observed.keys()):
            flag(f"Sample {index}",path,"Required field missing")
        try:
            xml, report = toolkit.build(data,profile)
        except LPAError:
            xml = None
        if xml is None or report["status"]!="local_checks_passed":
            flag(f"Sample {index}","local validation","Failed reviewed mapping, graph or XML checks")
        else:
            checked+=1
    return {"status":"REVIEW_REQUIRED" if issues else "NO_DRIFT_DETECTED","baseline":mode,
            "approval_id":profile["mapping_review"]["approval_id"],"source_count":len(actual),
            "sample_count":len(samples),"samples_passed":checked,"differences":issues,
            "can_apply":False,"execution_performed":False}
