"""Generate an offline, client-approved field projection. Never emit sample values."""
from base64 import b64encode
from importlib.resources import files
from pathlib import Path
from string import Template

from .applicants import MAX_BORROWERS
from .change_control import authorization
from .common import LPAError, file_hash, read_json, write_bytes, write_json
from .gaps import scoped_sources
from .mapping import check_profile
from .onboarding import check_repository_approval
from .repository import _check_code_review


def literal(text):
    # Keep client strings out of both languages' source grammars, including Java Unicode escapes.
    return 'b("' + b64encode(text.encode("utf-8")).decode("ascii") + '")'


def projection_rules(profile):
    rules = []
    for name, paths in sorted(scoped_sources(profile, bound_only=True).items()):
        mapping = profile["mappings"][name]
        if len(paths) != 1 or "constant" in mapping or "override_source" in mapping:
            raise LPAError("Native projection requires a unique reviewed application source")
        path, = paths
        if path.startswith("$/__lpa/"):
            continue  # Transaction identifiers are injected by the shared runtime.
        if path not in profile["mapping_review"]["shape"]:
            raise LPAError("Projection source outside the approved shape")
        pairs = [literal(x) for pair in sorted(mapping.get("enum_map", {}).items()) for x in pair]
        from .conversions import arguments
        pairs.extend(literal(v) for v in arguments(mapping))
        args = [literal(path), literal(mapping["field_key"]), literal(mapping.get("transform","identity")),
                str(mapping.get("on_missing") == "omit").lower(), "new String[]{" + ",".join(pairs) + "}"]
        rules.append("walk(data, "+", ".join(args)+", output);")
    if not rules:
        raise LPAError("No client fields to project")
    return rules


def generate_native(language, profile, catalog, out, root, workflow_file, keys):
    if not root or language not in {"java","csharp"}:
        raise LPAError("Native projection requires a reviewed Java or .NET repository")
    check_repository_approval(profile, root, workflow_file)
    check_profile(profile, catalog)
    review = profile["mapping_review"]
    if not profile.get("generation") or not review.get("binding_sha256"):
        raise LPAError("Native projection requires an approved generated binding preview")
    session = Path(review["workbook_path"]).parent
    directory = Path(out)
    if directory.exists() or directory.is_symlink() or any(
            directory.resolve().is_relative_to(p.resolve()) for p in (Path(root), session)):
        raise LPAError("Choose a fresh projection directory outside the repository and review")
    _check_code_review(read_json(session/"plan.json"), profile)
    verification = authorization(profile, keys)
    if read_json(session/"approved.json") != profile or (session/"rollback.json").exists():
        raise LPAError("Current client-approved session required")
    artifacts = ["review.xlsx","approved.json","binding-preview.json","review-state.json","workflow.diff","plan.json"]
    if profile["onboarding"].get("services"):
        artifacts.append("service-contract.json")
    if review.get("history_id"):
        artifacts.append("review-history.json")
    if keys is not None:
        artifacts.extend(["approval-request.json","approval.sig"])
    hashes = {f:file_hash(session/f) for f in artifacts}
    if hashes["review.xlsx"] != review["workbook_sha256"] or hashes["binding-preview.json"] != review["binding_sha256"]:
        raise LPAError("Reviewed files changed")
    graph = profile.get("application_graph")
    if not graph or any("number" in kinds for kinds in review["shape"].values()):
        raise LPAError("Native projection requires a reviewed borrower graph and exact string or integer amounts")
    lifecycle = []
    for role, path in sorted(profile.get("lifecycle_sources", {}).items()):
        source = literal(path)
        if role == "resubmission":
            call = (f"check(get(data,{source}) instanceof Boolean);" if language=="java"
                    else f"Get(data,{source}).GetBoolean();")
        else:
            call = (f"check(get(data,{source}) instanceof String && !id(get(data,{source})).isEmpty());"
                    if language=="java" else f"Check(Get(data,{source}).ValueKind==JsonValueKind.String && Id(Get(data,{source})).Length>0);")
        lifecycle.append(call)
    rules = projection_rules(profile)
    checks = [f'pin(review, "{name}", "{sha}");' for name, sha in hashes.items()]
    shape = [f'allow({literal(path)}, {literal(" ".join(kinds))});' for path,kinds in sorted(review["shape"].items())]
    ownership = ['owners(data, '+literal(g["source"])+', '+literal(g["owners"])+', ids);' for g in graph["ownership"]]
    template = Template(files("integration_tools").joinpath("templates", f"native-{language}.txt").read_text(encoding="utf8"))
    lines = "\n        ".join
    from .native_xml import xml_library
    from .native_policy import native_policy
    policy, contract_count=native_policy(profile,catalog,language,literal)
    body = template.substitute(policy=policy,xml=xml_library(profile,language,literal),**{k:literal(v) for k,v in graph.items() if k!="ownership"},
                               maximum=MAX_BORROWERS, pins=lines(checks), shape=lines(shape), lifecycle=lines(lifecycle),
                               rules=lines(rules), ownership=lines(ownership))
    directory.mkdir(parents=True, mode=0o700)
    source = directory/("ApprovedProjection.java" if language=="java" else "ApprovedProjection.cs")
    write_bytes(source, body.encode())
    report = {"language":language, "scope":"offline_field_projection_and_xml", "validation_required":True, "verification":verification,
              "approval_id":review["approval_id"], "catalog_id":catalog["catalog_id"],
              "bindings":len(rules),"field_contracts":contract_count,"local_transactions":True, "source":source.name, "sha256":file_hash(source)}
    write_json(directory/"manifest.json", report)
    return dict(report, status="generated", output=str(directory))
