"""Access packaged LPA runtime assets without repository-relative paths."""
from importlib.resources import files
from pathlib import Path

_RESOURCE_ROOT = files("integration_tools").joinpath("resources")


def resource_path(relative_path: str) -> Path:
    resource = _RESOURCE_ROOT.joinpath(*relative_path.split("/"))
    if not resource.is_file() and not resource.is_dir():
        raise FileNotFoundError(f"Packaged runtime resource is missing: {relative_path}")
    return Path(resource)


def has_resource(relative_path: str) -> bool:
    return _RESOURCE_ROOT.joinpath(*relative_path.split("/")).is_file()
