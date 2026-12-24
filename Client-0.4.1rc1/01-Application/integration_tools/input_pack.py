"""Resolve separately extracted local input packs without copying their files."""
from copy import deepcopy
from pathlib import Path

_REQUIRED_PATH_KEYS = (
    "workbook", "schema_root", "catalog", "rules", "error_reference",
    "credit_vendor_reference", "response_schema_root", "response_schema_manifest",
)


def resolve_adjacent_input_pack(config_path: Path, config: dict) -> dict:
    base = config_path.parent
    if not all(isinstance(config.get(key), str) for key in _REQUIRED_PATH_KEYS):
        return config

    def exists(root, key):
        path = root / config[key]
        return path.is_dir() if key in ("schema_root", "response_schema_root") else path.is_file()

    if all(exists(base, key) for key in _REQUIRED_PATH_KEYS):
        return config
    candidates = sorted(path for path in base.parent.glob("lpa-inputs-*") if path.is_dir())
    for root in candidates:
        if not all(exists(base, key) or exists(root, key) for key in _REQUIRED_PATH_KEYS):
            continue
        resolved = deepcopy(config)
        for key in _REQUIRED_PATH_KEYS + ("feedback_reference", "response_field_reference"):
            if resolved.get(key) and not exists(base, key):
                resolved[key] = str((root / resolved[key]).resolve())
        return resolved
    return config
