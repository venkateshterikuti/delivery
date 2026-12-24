"""Client code authorization and linked local receipts. Private signing keys stay outside the toolkit."""
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
import tempfile

from .common import LPAError, digest, json_bytes, read_json, write_bytes


def reviewer_policy(config):
    from .trial import build_key
    build_key(config)
    if "code_reviewers" not in config:
        return None
    keys = config["code_reviewers"]
    if not isinstance(keys, dict) or not keys:
        raise LPAError("Configure at least one trusted reviewer public key")
    try:
        if any(not isinstance(name,str) or not name.strip() or len(key)!=64 or len(bytes.fromhex(key))!=32 for name,key in keys.items()):
            raise ValueError
    except (TypeError, ValueError):
        raise LPAError("Each reviewer needs a 32-byte Ed25519 public key in hexadecimal") from None
    return keys


def authorization(profile, keys, *, prepare=False):
    expected = profile["onboarding"].get("reviewers_id")
    if expected != (digest(keys) if keys is not None else None):
        raise LPAError("Reviewer policy changed. Repeat onboarding with the trusted configuration.")
    if keys is None:
        return "workbook"
    review = profile["mapping_review"]
    name = review["reviewer"]
    if name not in keys:
        raise LPAError("Reviewer is not in the trusted code reviewer list")
    directory = Path(review["workbook_path"]).parent
    request = directory/"approval-request.json"
    signature = directory/"approval.sig"
    payload = json_bytes({"purpose":"lpa-code-approval-v1", "actions":["apply","exact rollback"],
                          **({"history_id":review["history_id"]} if review.get("history_id") else {}),
                          "reviewer":name, "approval_id":review["approval_id"],
                          "repository":profile["onboarding"]["repository"], "plan_id":review["approved_plan_id"],
                          "diff_sha256":profile["onboarding"]["diff_sha256"],
                          "workbook_sha256":review["workbook_sha256"], "binding_sha256":review.get("binding_sha256"),
                          "validated_samples":review["validated_samples"], "reviewers_id":expected})
    if prepare and not request.exists():
        write_bytes(request, payload)
    if not request.is_file() or request.read_bytes() != payload:
        raise LPAError("Signature request differs from the reviewed change. Start a fresh session.")
    if not signature.is_file():
        if prepare:
            return None
        raise LPAError("Trusted reviewer signature required")
    return "ed25519:" + verify_signature(keys[name], signature.read_bytes(), payload, "reviewer")


def verify_signature(key, signature, payload, role):
    try:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    except ImportError:
        raise LPAError("Install the signing extra to verify Ed25519 approval") from None
    raw = bytes.fromhex(key)
    try:
        Ed25519PublicKey.from_public_bytes(raw).verify(signature, payload)
    except (InvalidSignature, ValueError):
        raise LPAError(f"Invalid {role} signature for this exact change") from None
    return hashlib.sha256(raw).hexdigest()


def event(profile, plan, signer, previous=None, build=None):
    review = profile["mapping_review"]
    body = {"status":"rolled_back" if previous else "applied","plan_id":plan["plan_id"],
            "repository_id":plan["repository_id"], "approval_id":review["approval_id"],
            "reviewer":review["reviewer"], "verification":signer, "previous":previous,
            "time_utc":datetime.now(timezone.utc).isoformat(), "tests_run":False,
            "originals_preserved_in_plan":True, "files":[e["path"] for e in plan["files"]],
            "changes":[{k:e[k] for k in ("path","before_sha256","after_sha256","mode")} for e in plan["files"]]}
    if build:
        body["external_build"] = build
    return {**body,"event_id":digest(body)}


def publish(path, receipt):
    """Atomic create without overwriting a receipt. Failure aborts the source transaction."""
    dest = Path(path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=dest.parent)
    try:
        with os.fdopen(fd,"wb") as handle:
            handle.write(json_bytes(receipt))
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.link(tmp, dest)
        except FileExistsError:
            raise LPAError("A change receipt already exists. Use a fresh review.") from None
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def verify_receipt(path, profile, plan, signer):
    saved = read_json(path)
    build = None
    verifier = profile["onboarding"].get("build_verifier")
    if verifier:
        from .trial import manifest, verify_results
        session = Path(profile["mapping_review"]["workbook_path"]).parent
        original = manifest(profile, plan, read_json(session/"repository.json"))
        build = verify_results(session, original, verifier)
    expected = event(profile, plan, signer, build=build)
    expected.pop("event_id")
    expected["time_utc"] = saved.get("time_utc")
    if not expected["time_utc"] or saved != {**expected,"event_id":digest(expected)}:
        raise LPAError("Apply receipt does not match the approved change")
    return saved["event_id"]
