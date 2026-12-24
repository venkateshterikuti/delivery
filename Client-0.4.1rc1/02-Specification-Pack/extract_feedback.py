"""Rebuild the local feedback dictionary from the preserved public matrix."""
import hashlib
from pathlib import Path

from openpyxl import load_workbook

SHEET = "Prod as of 11.15.2026"
SHA256 = "e90fc88490d163f60e35976f385d4b523a630dec8469f0a7fc78872f519799a5"
COLUMNS = {
    "Application Message Code": "code", "Category": "category", "Application Message Text": "message_text",
    "First Deployed Date": "first_deployed_date", "Last Deployed Text Change Date": "last_deployed_text_change_date",
    "Risk Class": "risk_class", "Mortgage Type": "mortgage_type", "Product Offering Type": "product_offering_type",
    "Sub Product Offering Type": "sub_product_offering_type", "Message Criticality": "message_criticality",
    "Action Type": "action_type",
}


def extract(source: Path):
    if hashlib.sha256(source.read_bytes()).hexdigest() != SHA256:
        raise ValueError("The workbook changed. Review the snapshot and column layout before importing.")
    workbook = load_workbook(source, read_only=True, data_only=True, keep_links=False)
    try:
        rows = workbook[SHEET].values
        if tuple(COLUMNS) != next(rows):
            raise ValueError("Unexpected feedback columns")
        entries = []
        for index, row in enumerate(rows, 2):
            if all(value is None for value in row):
                continue
            entry = dict(zip(COLUMNS.values(), row, strict=True))
            if not entry["code"] or not entry["message_text"]:
                raise ValueError(f"Incomplete feedback record at row {index}")
            entry["code"] = entry["code"].strip()
            entries.append({**entry, "source_row": index})
    finally:
        workbook.close()
    if len(entries) != 1750 or len({entry["code"] for entry in entries}) != 1750:
        raise ValueError("Snapshot row count or unique code count differs from the reviewed matrix")
    return {"reference_format": 1, "reference_type": "feedback_messages", "coverage": "partial",
            "source": {"document": source.name, "sha256": SHA256, "sheet": SHEET,
                       "as_of": "2026-11-15", "range": "A1:K1751"},
            "production_messages": entries}
