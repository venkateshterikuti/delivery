"""Export reviewed source pairs without executing client build tools. Verify external CI evidence."""
from pathlib import Path
import hashlib
import shutil

from .common import LPAError, digest, read_json, write_bytes, write_json
from .repository import _apply_plan, _check_code_review, inspect_repository, validate_client_repository


def build_key(config):
    """Fail closed when an enterprise policy or a build key was requested."""
    mode = config.get("approval_mode", "standard")
    if mode == "standard" and "build_verifier" not in config:
        return None
    if mode != "enterprise":
        raise LPAError("Use enterprise approval_mode with a build_verifier or standard without one")
    key = config.get("build_verifier")
    if not isinstance(key, str) or len(key) != 64 or any(c not in "0123456789abcdefABCDEF" for c in key):
        raise LPAError("Enterprise mode requires a 32-byte Ed25519 build_verifier public key")
    reviewers = config.get("code_reviewers")
    if not isinstance(reviewers, dict) or not reviewers or any(
            not isinstance(value, str) or value.lower() == key.lower() for value in reviewers.values()):
        raise LPAError("Enterprise mode requires trusted code_reviewers separate from the build key")
    return key.lower()


def manifest(profile, plan, inventory):
    from .regression import sources
    before = sources(inventory)
    if (inventory["truncated"] or inventory["unreadable_sources"] or
            digest(before) != profile["onboarding"]["repository"]["source_sha256"]):
        raise LPAError("Incomplete or stale trial source inventory")
    after = dict(before)
    for entry in plan["files"]:
        if entry["before_sha256"] != before.get(entry["path"]):
            raise LPAError("Trial requires inventoried source files")
        after[entry["path"]] = entry["after_sha256"]
    body = {"purpose":"lpa-offline-trial-v1", "approval_id":profile["mapping_review"]["approval_id"],
            "plan_id":plan["plan_id"], "repository_id":plan["repository_id"],
            "baseline":before, "candidate":after}
    from .contract_tests import generate
    if profile["onboarding"].get("contract_version")==1:
        body["contract"]=generate(profile)
    return {**body, "trial_id":digest(body)}


def require_generated_checks(trial):
    if not trial.get("contract",{}).get("tests"):
        raise LPAError("Start a fresh review to generate integration checks for this plan")


def export_trial(root, session, output, keys, verifier, *, check=False):
    from .change_control import authorization
    from .onboarding import check_repository_approval
    root = validate_client_repository(root)
    session = Path(session).resolve()
    target = Path(output).resolve()
    if (target.is_relative_to(root) or target.is_relative_to(session) or target.exists()!=check
            or Path(output).is_symlink() or (session/"rollback.json").exists()):
        raise LPAError("Use a fresh external trial directory and a current session")
    profile, plan = read_json(session/"approved.json"), read_json(session/"plan.json")
    check_repository_approval(profile, root, plan.get("workflow_file"))
    if _check_code_review(plan, profile).resolve() != session:
        raise LPAError("Wrong review directory")
    authorization(profile, keys)
    if verifier != profile["onboarding"].get("build_verifier"):
        raise LPAError("Build verifier changed. Start a new review")
    _apply_plan(root, plan, preview=True)
    trial = manifest(profile, plan, inspect_repository(root))
    require_generated_checks(trial)
    if check:
        verify_snapshots(target,trial)
        return {"status":"verified", "trial_id":trial["trial_id"], "execution_performed":False}
    edits = {e["path"]:e["after"].encode() for e in plan["files"]}
    target.mkdir(mode=0o700, parents=True)
    try:
        for side in ("baseline","candidate"):
            for name, expected in trial[side].items():
                if side == "candidate" and name in edits:
                    data = edits[name]
                else:
                    source = root/name
                    if source.resolve() != source or not source.is_file():
                        raise LPAError("Trial source moved")
                    data = source.read_bytes()
                if hashlib.sha256(data).hexdigest() != expected:
                    raise LPAError("Trial source changed")
                write_bytes(target/side/name, data)
        if trial.get("contract",{}).get("file"):
            from .contract_tests import native_check
            name,body=native_check(plan["language"],trial["contract"]["sample_id"])
            write_bytes(target/name,body)
        write_json(target/"trial.json", trial)
    except Exception:
        shutil.rmtree(target)
        raise
    return {"status":"exported", "trial_id":trial["trial_id"], "output":str(target),
            "execution_performed":False, "build_signature_required":bool(verifier)}


def verify_snapshots(directory, trial):
    from .common import file_hash
    expected={"trial.json","baseline","candidate"}
    contract=trial.get("contract",{})
    if contract.get("file"):
        expected.add(contract["file"])
        check=directory/contract["file"]
        if check.is_symlink() or not check.is_file() or file_hash(check)!=contract["sha256"]:
            raise LPAError("Generated native check changed")
    if (not directory.is_dir() or {p.name for p in directory.iterdir()}!=expected
            or any(p.is_symlink() for p in directory.iterdir())
            or not (directory/"trial.json").is_file() or read_json(directory/"trial.json")!=trial):
        raise LPAError("Trial package differs from approved manifest")
    for side in ("baseline","candidate"):
        base = directory/side
        seen = set()
        if not base.is_dir():
            raise LPAError("Missing trial snapshot")
        for path in base.rglob("*"):
            if path.is_symlink():
                raise LPAError("Trial links are prohibited")
            if path.is_dir():
                continue
            name = path.relative_to(base).as_posix()
            if name not in trial[side] or not path.is_file() or file_hash(path)!=trial[side][name]:
                raise LPAError("Trial content differs from approval")
            seen.add(name)
        if seen!=set(trial[side]):
            raise LPAError("Trial files are missing")


def verify_results(directory, trial, key):
    from .change_control import verify_signature
    source, signature = directory/"build-results.json", directory/"build-results.sig"
    if not source.is_file() or not signature.is_file():
        raise LPAError("Signed build results required before applying this change")
    from .common import parse_json
    raw = source.read_bytes()
    verify_signature(key, signature.read_bytes(), raw, "build")
    results = parse_json(raw.decode("utf-8"))
    required = {"purpose","trial_id","baseline","candidate"}
    if (not isinstance(results,dict) or set(results)!=required or
            results["purpose"]!="lpa-build-results-v1" or results["trial_id"]!=trial["trial_id"]):
        raise LPAError("Signed build results belong to another trial")
    for side in ("baseline","candidate"):
        record = results[side]
        if (not isinstance(record,dict) or set(record)!={"compiled","passed","failed"} or
                record["compiled"] is not True or type(record["failed"]) is not int or record["failed"] != 0
                or not isinstance(record["passed"],list) or not record["passed"]
                or any(not isinstance(t,str) or not t.strip() for t in record["passed"])
                or len(set(record["passed"]))!=len(record["passed"])):
            raise LPAError("Require successful compilation and named passing tests on both snapshots")
    if not set(results["baseline"]["passed"]).issubset(results["candidate"]["passed"]):
        raise LPAError("Candidate omitted baseline tests")
    if not set(trial.get("contract",{}).get("tests",[])).issubset(results["candidate"]["passed"]):
        raise LPAError("Missing generated integration tests in signed results")
    return {"trial_id":trial["trial_id"],"results_sha256":hashlib.sha256(raw).hexdigest(),
            "passed":len(results["candidate"]["passed"])}
