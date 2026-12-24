"""Discover sample structure without copying loan values into reports."""
from collections import defaultdict
from .common import LPAError


def discover(data):
    fields = defaultdict(lambda: {"types": set(), "observations": 0})

    def visit(value, path):
        kind = ("null" if value is None else "boolean" if isinstance(value, bool) else
                "object" if isinstance(value, dict) else "array" if isinstance(value, list) else
                "integer" if isinstance(value, int) else "number" if isinstance(value, float) else "string")
        fields[path]["types"].add(kind)
        fields[path]["observations"] += 1
        if isinstance(value, dict):
            for key, child in value.items():
                if key == "*":
                    raise LPAError("A literal star key conflicts with the collection wildcard. Rename it in the adapter.")
                visit(child, path + "/" + key.replace("~", "~0").replace("/", "~1"))
        elif isinstance(value, list):
            for child in value:
                visit(child, path + "/*")

    visit(data, "$")
    return {"discovery_format": 1, "basis": "Observed sample only; absence is not optionality.",
            "fields": [{"path": p, "types": sorted(v["types"]), "observations": v["observations"]}
                       for p, v in sorted(fields.items())]}
