"""Hashes and metadata for requests produced by the toolkit."""
import hashlib
from pathlib import Path

from .common import LPAError, digest, file_hash, read_json

PROVENANCE_FORMAT = 1


def xml_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def provenance_path(request_path: str | Path) -> Path:
    path = Path(request_path)
    return path.with_name(path.name + ".provenance.json")


def build_provenance(*, input_data: dict, profile: dict, xml: bytes,
                     context: dict | None, toolkit_identity: str) -> dict:
    return {
        "provenance_format": PROVENANCE_FORMAT,
        "generator": "integration_tools", "toolkit_identity": toolkit_identity,
        "input_sha256": digest(input_data), "profile_sha256": digest(profile),
        "context_sha256": digest(context) if context is not None else None,
        "xml_sha256": xml_sha256(xml),
    }


def verify_provenance(request_path: str | Path, request_xml: bytes | str,
                      provenance_path_value: str | Path | None = None) -> dict:
    if isinstance(request_xml, str):
        request_xml = Path(request_xml).read_bytes()
    sidecar = Path(provenance_path_value) if provenance_path_value else provenance_path(request_path)
    if not sidecar.is_file():
        raise LPAError("Generated request provenance is required; manually supplied XML is inspection-only")
    try:
        record = read_json(sidecar)
    except (OSError, ValueError, TypeError):
        raise LPAError("Request provenance is missing or invalid") from None
    if record.get("provenance_format") != PROVENANCE_FORMAT or record.get("generator") != "integration_tools":
        raise LPAError("Request provenance format is unsupported")
    if record.get("xml_sha256") != xml_sha256(request_xml):
        raise LPAError("Request XML does not match its generated provenance")
    return {
        "provenance_path": str(sidecar), "provenance_sha256": file_hash(sidecar),
        "xml_sha256": record["xml_sha256"], "toolkit_identity": record.get("toolkit_identity"),
    }
