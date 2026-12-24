"""Extract source evidence; prose and formatting are not executable rules."""
import re
import warnings
from datetime import date, datetime
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.cell.rich_text import CellRichText

from .common import LPAError, digest, file_hash

MAIN = "7-LPA XML Req File Data Reqts"
REFERENCE_SHEETS = ["7.1-LPA XML Req File v6.1 Amend", "8-Supported Enums",
                    "9-ulad and lpa EXTENSIONs", "10-xlink RELATIONSHIPs",
                    "12-Container Cardinality", "4-Revision Log"]
COLUMNS = {
    "A": "sort_id", "B": "uid", "C": "xpath", "D": "parent", "E": "cardinality",
    "F": "term", "G": "definition", "H": "context", "I": "enumerations",
    "J": "conditionality", "K": "condition", "L": "business_logic",
    "M": "format", "N": "notes", "O": "conventional", "P": "fha", "Q": "va",
    "R": "minimum_data", "S": "counselor_conditionality", "T": "counselor_condition",
    "U": "counselor_notes", "V": "form_field_id", "W": "form_field_reference",
}


def text_value(value):
    if value is None:
        return ""
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def font_evidence(font):
    color = font.color
    return {"strike": bool(font.strike), "italic": bool(font.i), "bold": bool(font.b),
            "color": {"type": color.type, "value": str(color.value)} if color else None}


def cell_evidence(cell):
    result = {"text": text_value(cell.value), "font": font_evidence(cell.font)}
    if isinstance(cell.value, CellRichText):
        result["runs"] = [{"text": part if isinstance(part, str) else part.text,
                           "font": None if isinstance(part, str) else font_evidence(part.font)}
                          for part in cell.value]
    if cell.data_type == "f":
        result["formula"] = True
    return result


def schema_manifest(schema_root):
    root = Path(schema_root).resolve()
    files = sorted(root.rglob("*.xsd"))
    if not files:
        raise LPAError("No XSD sources found")
    return [{"path": str(p.relative_to(root)), "sha256": file_hash(p)} for p in files]


def build_catalog(workbook, schema_root, release="6.1.00"):
    workbook = Path(workbook)
    # This warning concerns saving; this importer never saves the native workbook.
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message="Data Validation extension is not supported.*")
        book = load_workbook(workbook, data_only=False, rich_text=True)
    try:
        if MAIN not in book.sheetnames or any(s not in book.sheetnames for s in REFERENCE_SHEETS):
            raise LPAError("Unsupported workbook layout: required sheets are missing")
        sheet = book[MAIN]
        for address, expected in {"B3": "Unique ID", "C3": "XPath", "F3": "Attribute Term",
                                  "J3": "Conditionality", "N3": "Implementation Notes"}.items():
            if expected not in text_value(sheet[address].value):
                raise LPAError(f"Unsupported workbook header at {MAIN}!{address}")
        fields, source_rows, keys = [], [], set()
        for row in range(4, sheet.max_row + 1):
            cells = {col: cell_evidence(sheet[f"{col}{row}"]) for col in COLUMNS
                     if sheet[f"{col}{row}"].value is not None}
            if not cells:
                continue
            source_rows.append({"row": row, "cells": cells})
            values = {name: cells.get(col, {}).get("text", "") for col, name in COLUMNS.items()}
            term, xpath = values["term"], values["xpath"]
            if not (values["uid"] and xpath.startswith("MESSAGE") and
                    re.fullmatch(r"(?:\w+:)?[A-Za-z_][A-Za-z_0-9]*", term)):
                continue
            if term.split(":")[-1].isupper():
                continue  # containers remain in the source rows, not scalar mappings
            attribute = bool(sheet[f"F{row}"].font.i) or term.startswith("xlink:")
            kind = "attribute" if attribute else "element"
            key = f"{values['uid']}:{digest([xpath, term, kind])[:12]}"
            if key in keys:
                raise LPAError(f"Duplicate field identity at source row {row}; review source layout")
            keys.add(key)
            fields.append({"key": key, **values, "kind": kind,
                           "kind_basis": "workbook typography; XSD remains authoritative",
                           "source": {"sheet": MAIN, "row": row, "term_cell": f"F{row}"}})
        tables = {}
        for name in REFERENCE_SHEETS:
            rows = []
            for cells in book[name]:
                populated = {c.column_letter: cell_evidence(c) for c in cells if c.value is not None}
                if populated:
                    rows.append({"row": cells[0].row, "cells": populated})
            tables[name] = rows
        result = {
            "catalog_format": 1, "release": release,
            "source": {"workbook": workbook.name, "workbook_sha256": file_hash(workbook),
                       "schemas": schema_manifest(schema_root)},
            "fields": fields, "source_rows": source_rows, "reference_tables": tables,
            "interpretation": "Raw workbook evidence. Prose, enums, amendments and formatting require review before execution.",
        }
        result["catalog_id"] = digest(result)
        return result
    finally:
        book.close()


def check_catalog(catalog):
    if catalog.get("catalog_format") != 1:
        raise LPAError("Unsupported catalog format")
    if catalog.get("catalog_id") != digest({k: v for k, v in catalog.items() if k != "catalog_id"}):
        raise LPAError("Catalog content does not match its fingerprint; rebuild the catalog")


def query(catalog, search):
    check_catalog(catalog)
    needle = search.casefold()
    return [f for f in catalog["fields"] if needle == f["uid"].casefold() or
            needle in " ".join(str(f[k]) for k in ("key", "term", "xpath", "context", "definition")).casefold()]
