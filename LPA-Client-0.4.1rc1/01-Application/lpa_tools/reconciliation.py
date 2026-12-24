"""A read-only interpretation of the reviewed workbook. Source keys remain stable."""
import re
from collections import defaultdict

from .catalog import check_catalog, schema_manifest
from .common import LPAError, digest
from .requirements_policy import CATALOG_ID, POLICY_VERSION


def interpretations(catalog):
    """Only derive alternatives inside the source identity reviewed for this policy."""
    if catalog.get("catalog_id") != CATALOG_ID:
        return {}
    check_catalog(catalog)
    table = "8-Supported Enums"
    references = defaultdict(list)
    for row in catalog["reference_tables"][table]:
        cells = row["cells"]
        if any(c.get("formula") or c.get("font", {}).get("strike") for c in cells.values()):
            continue
        uid, name, values, form = (cells.get(k, {}).get("text", "") for k in "ABCE")
        if re.fullmatch(r"[A-Za-z_]\w*", name):
            references[uid].append((name, values, form, row["row"]))
    result = {}
    for field in catalog["fields"]:
        source = field["source"]
        uid = field["uid"]
        leaf = field["xpath"].rsplit("/", 1)[-1]
        if field["parent"] == leaf + "S" and leaf.isidentifier():
            result[field["key"]] = ("parent", leaf, source["sheet"]+"!C"+str(source["row"]))
        if field["conditionality"] == field["counselor_conditionality"] == "N/A":
            options = references[uid]
            if len(options) == 1:
                name, values, form, line = options[0]
                if (name != field["term"] and values and values == field["enumerations"]
                        and form and form == field["form_field_id"]):
                    result[field["key"]] = ("term", name, table+"!B"+str(line))
    return result


def review_catalog(catalog, schema_root):
    from .schema_audit import audit_catalog
    check_catalog(catalog)
    if schema_manifest(schema_root) != catalog["source"]["schemas"]:
        raise LPAError("Request schema sources differ from the reviewed catalog")
    audit = audit_catalog(catalog, schema_root)
    if audit["findings"] or catalog["catalog_id"] != CATALOG_ID:
        raise LPAError("Unresolved request contract. Review the catalog and schema before onboarding.")
    rows = audit["resolutions"]
    return {"policy": POLICY_VERSION, "rows": rows, "exceptions":{f["uid"]:f["status"] for f in audit["findings"]},
            "identity": digest([POLICY_VERSION, catalog["catalog_id"], rows])}


def verify_sources(catalog, schema_root, workbook):
    from .common import file_hash
    check_catalog(catalog)
    if catalog["catalog_id"] != CATALOG_ID or file_hash(workbook) != catalog["source"]["workbook_sha256"]:
        raise LPAError("Workbook or policy differs from the reviewed catalog. Review sources again.")
    if schema_manifest(schema_root) != catalog["source"]["schemas"]:
        raise LPAError("Request schema sources differ from the reviewed catalog")


def corroborate(catalog, workbook, resolutions):
    """Confirm active parent repairs against cardinality and illustrated hierarchy."""
    from openpyxl import load_workbook
    import warnings
    table="12-Container Cardinality"
    illustration="13-Illustrated LPA XML Req File"
    parents=[r for r in resolutions if r[1]=="parent_mismatch" and r[6]!="N/A"]
    if not parents:
        return []
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore",message="Data Validation extension is not supported.*")
        book=load_workbook(workbook,read_only=True,keep_links=False)
        try:
            illustrated=[(i,[str(v).strip() for v in row if v is not None])
                         for i,row in enumerate(book[illustration].values,1)]
        finally:
            book.close()
    proof=[]
    for uid,_,_,canonical,*_ in parents:
        term=next(f["term"] for f in catalog["fields"] if f["uid"]==uid)
        current=None
        matches=[]
        for row in catalog["reference_tables"][table]:
            cells=row["cells"]
            name=cells.get("B",{}).get("text","")
            if "C" in cells and "D" in cells:
                current=name
            if cells.get("A",{}).get("text")==uid and term==name and current==canonical:
                matches.append(row["row"])
        pictures=[i for i,values in illustrated if canonical in values and term in values and
                  values.index(canonical)<values.index(term)]
        if len(matches)!=1 or len(pictures)!=1:
            raise LPAError("Unresolved cardinality or illustration conflict for "+uid)
        proof.append([uid,canonical,term,table+" row "+str(matches[0]),illustration+" row "+str(pictures[0])])
    return proof
