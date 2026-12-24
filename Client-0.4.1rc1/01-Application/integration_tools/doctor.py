"""Read-only checks for a separately supplied local specification pack."""
from pathlib import Path
from urllib.parse import urlparse

from lxml import etree

from .input_pack import resolve_adjacent_input_pack
from .catalog import check_catalog
from .common import LPAError, file_hash, read_json
from .xml_tools import compile_schema, compile_response_schema


INPUTS = {
    "workbook": "file", "schema_root": "directory", "catalog": "file",
    "rules": "file", "error_reference": "file", "credit_vendor_reference": "file",
    "response_schema_root": "directory", "response_schema_manifest": "file",
}


OPTIONAL_INPUTS = {"feedback_reference": "file", "response_field_reference": "file"}


def check_setup(config_path):
    """Check file availability and pack consistency, never service acceptance."""
    config_path = Path(config_path).resolve()
    checks = []

    def record(name, status, **details):
        checks.append({"check": name, "status": status, **details})

    def result():
        ready = bool(checks) and all(c["status"] == "pass" for c in checks)
        return {
            "setup_report_format": 1,
            "status": "offline_inputs_verified" if ready else "setup_required",
            "offline_inputs_verified": ready,
            "submission_ready": False,
            "checks": checks,
            "next_step": "Run the offline tests and demo." if ready else
                "Supply or correct the local files listed below; see 02-Specification-Pack/README.md. Rerun lpa doctor.",
            "scope": "File availability, reference formats and source identities only. "
                     "Client mappings, complete business coverage and service acceptance require separate review.",
        }

    try:
        config = read_json(config_path)
        if not isinstance(config, dict):
            raise LPAError("Expected configuration object")
        config = resolve_adjacent_input_pack(config_path, config)
    except (OSError, ValueError):
        record("configuration", "missing" if not config_path.exists() else "invalid",
               path=str(config_path))
        return result()
    record("configuration", "pass")

    paths = {}
    for key, kind in {**INPUTS, **OPTIONAL_INPUTS}.items():
        if key in OPTIONAL_INPUTS and config.get(key) is None:
            continue
        value = config.get(key)
        try:
            parsed = urlparse(value) if isinstance(value, str) else None
            windows_drive = bool(parsed and len(parsed.scheme) == 1 and value[1:3] in (":\\", ":/"))
            valid = (isinstance(value, str) and bool(value.strip()) and "\x00" not in value
                     and (not parsed.scheme or windows_drive) and not value.startswith("//"))
        except ValueError:
            valid = False
        if not valid:
            record(key, "invalid", action="Set a local filesystem path in lpa-project.json.")
            continue
        path = config_path.parent / value
        paths[key] = path
        exists = path.is_dir() if kind == "directory" else path.is_file()
        record(key, "pass" if exists else "missing", path=value, expected=kind)

    for key in ("release", "request_entry", "response_schema_id"):
        value = config.get(key)
        if not isinstance(value, str) or not value.strip():
            record(key, "invalid", action="Set this configuration value from the reviewed specification pack.")
    if any(c["status"] != "pass" for c in checks):
        return result()

    # Do not emit parser exceptions: source data may appear in their messages.
    def verify(name, action, correction):
        try:
            action()
        except (OSError, ValueError, KeyError, TypeError, AttributeError, etree.LxmlError):
            record(name, "invalid", action=correction)
            return False
        record(name, "pass")
        return True

    catalog = {}

    def catalog_identity():
        catalog.update(read_json(paths["catalog"]))
        check_catalog(catalog)
        if catalog["release"] != config["release"]:
            raise LPAError("Release mismatch")
        if file_hash(paths["workbook"]) != catalog["source"]["workbook_sha256"]:
            raise LPAError("Workbook mismatch")

    catalog_ok = verify("catalog_identity", catalog_identity,
                        "Use the matching workbook, catalog and release; review changes before rebuilding.")

    def rules_identity():
        rules = read_json(paths["rules"])
        if (rules.get("ruleset_format") != 1 or not isinstance(rules.get("rules"), list)
                or not rules["rules"] or rules.get("catalog_id") != catalog["catalog_id"]):
            raise LPAError("Rules mismatch")

    if catalog_ok:
        verify("rules_identity", rules_identity, "Supply rules reviewed for this catalog identity.")
        if 'fields' in catalog:
            from .requirements import compile_requirements
            verify('request_policy_identity', lambda: compile_requirements(catalog),
                   'Review the complete request policy for this catalog; do not change its pinned identity alone.')
        verify("request_schema", lambda: compile_schema(paths["schema_root"], config["request_entry"], catalog),
               "Supply the matching request XSD directory, including every local dependency.")
    else:
        record("rules_identity", "blocked", action="Correct catalog_identity first.")
        record("request_schema", "blocked", action="Correct catalog_identity first.")
    verify("response_schema", lambda: compile_response_schema(paths["response_schema_root"],
           paths["response_schema_manifest"], config["response_schema_id"]),
           "Supply the matching response XSD directory and reviewed manifest. Keep its provenance.")

    def references(key, groups, required):
        reference = read_json(paths[key])
        if reference.get("reference_format") != 1 or any(k not in reference for k in required):
            raise LPAError("Unsupported reference format")
        for group, fields in groups.items():
            rows = reference[group]
            if not isinstance(rows, list) or any(
                    not isinstance(row, dict) or any(f not in row for f in fields) for row in rows):
                raise LPAError("Unsupported reference entries")

    verify("error_reference_format", lambda: references("error_reference", {
        "processing_error_codes": ("code", "summary"),
        "http_status_codes": ("code", "description", "component_summary"),
    }, ("source",)), "Supply errors.json in the toolkit reference format; coverage remains partial.")
    verify("credit_vendor_reference_format", lambda: references("credit_vendor_reference", {
        "credit_reporting_companies": ("name",), "technical_affiliates": ("name", "ta_code", "codes_by_crc"),
    }, ("source", "null_meaning", "limitations")),
        "Supply credit-vendors.json in the toolkit reference format; effective dates need separate review.")
    if "feedback_reference" in paths:
        verify("feedback_reference_format", lambda: references("feedback_reference", {
            "production_messages": ("code", "message_text"),
        }, ("source", "reference_type")), "Supply feedback-messages.json in the toolkit reference format.")
    if "response_field_reference" in paths:
        def response_field_reference_format():
            reference = read_json(paths["response_field_reference"])
            if (reference.get("reference_format") != 1 or reference.get("reference_type") != "response_field_inventory"
                    or not isinstance(reference.get("release"), str) or not isinstance(reference.get("source"), dict)
                    or not isinstance(reference.get("fields"), list) or not reference["fields"]):
                raise LPAError("Unsupported response field reference format")
            required = {"id", "path", "name", "parent", "cardinality", "business_context", "interpretation_status", "source"}
            allowed_statuses = {"implemented_structural", "metadata_only", "review_required"}
            for field in reference["fields"]:
                if (not isinstance(field, dict) or not required.issubset(field)
                        or not isinstance(field["source"], dict)
                        or not isinstance(field["source"].get("sheet"), str)
                        or field["source"].get("row") is not None and not isinstance(field["source"]["row"], int)
                        or field["interpretation_status"] not in allowed_statuses):
                    raise LPAError("Unsupported response field entry")
        verify("response_field_reference_format", response_field_reference_format,
               "Supply response-fields.json with provenance and metadata-only interpretation statuses.")
    return result()
