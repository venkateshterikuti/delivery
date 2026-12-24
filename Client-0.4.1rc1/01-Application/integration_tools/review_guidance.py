"""Evidence for a new review. No approvals, reviewer details or notes are imported."""
from collections import defaultdict
from pathlib import Path

from .approval import approval_id, internal_sources
from .common import LPAError, digest, read_json


def incremental(profile, report, analysis, inventory, baseline):
    evidence = profile["onboarding"]
    repo = evidence["repository"]
    options = profile.get("generation", {})
    dependencies = set(analysis["workflow_dependencies"])
    for row in evidence.get("business_flow", []):
        if row[-1] != "SQL declaration only":
            dependencies.add(row[0])
    for trace in evidence.get("traces", []):
        dependencies.update(trace.get(k) for k in ("path","declaration","schema"))
    for row in evidence.get("services", {}).get("rows", []):
        dependencies.update((row[2],row[6],row[14]))
    inputs = {r["path"]: r["sha256"] for r in inventory["files"] if r["path"] in dependencies}
    shared = digest({
        "version": 2, "scorer": report.get("scorer_version"),
        "policy": evidence.get("contract_identity"), "client": profile["client_id"], "catalog": profile["catalog_id"],
        "repository": repo["repository_id"], "language": repo["language"], "workflow": repo["workflow_file"],
        "site": evidence.get("site"), "sources": inputs, "plan": evidence.get("plan_id"),
        "services": evidence.get("services",{}).get("contract_id"),
        "options": {k:v for k,v in options.items() if k not in ("glossary","transforms")},
        "template": None if options else {k:v for k,v in profile.items() if k not in ("onboarding","mapping_review")},
    })
    details = defaultdict(list)
    for key in ("sample_evidence","draft_lineage","references","conversions","model_leads","calculations"):
        for row in evidence.get(key, []):
            details[row[0]].append([key,row])
    marks = {}
    for row in report["fields"]:
        path = row["path"]
        marks[path] = digest([shared,row,details[path],options.get("glossary",{}).get(path),
                              options.get("transforms",{}).get(path),evidence.get("origins",{}).get(path),
                              evidence.get("observed_formats",{}).get(path)])
    evidence["review_fingerprints"] = marks
    if not baseline:
        return
    comparison = evidence["regression"]
    previous = read_json(Path(baseline)/"approved.json")
    if approval_id(previous) != comparison["approval_id"] or previous["mapping_review"]["approval_id"] != comparison["approval_id"]:
        raise LPAError("Baseline changed during comparison")
    prior = previous["onboarding"]
    # Invalidate uncertain provenance. Older sessions without field fingerprints reopen.
    unsafe = analysis["partial"] or any(category in {"Approval","Inventory","Service","Catalog","Observation"}
                                       for category,_,_ in comparison["differences"])
    rows = []
    old = previous["reviewed_sources"]
    for path in sorted(old.keys() | marks.keys()):
        answer = old.get(path,{})
        if path not in marks:
            state = "Removed"
        elif path not in old:
            state = "Added"
        elif unsafe or prior.get("review_fingerprints",{}).get(path) != marks[path]:
            state = "Reopened"
        else:
            state = "Retained"
        rows.append([path,state,answer.get("decision","") if state=="Retained" else "",
                     answer.get("field_key","") if state=="Retained" else ""])
    evidence["previous_work"] = rows


def questions(report, profile, state):
    evidence = profile["onboarding"]
    answered = profile.get("reviewed_sources", {})
    internal = internal_sources(profile)
    rejected = {r["source_path"]:r["reason"] for r in state.get("rejected",[])}
    result = []
    def ask(path, topic, text):
        result.append(dict(path=path,topic=topic,question=text))

    options = profile.get("generation")
    if options is not None:
        if not options.get("scope_description"):
            ask("$","Scope","Which products and scenarios does this workflow support?")
        if not options.get("application_graph") and any("/*" in r["path"] for r in report["fields"]):
            ask("$","Relationships","Which collections and identifiers link borrowers, employers, income and ownership?")
            return result
    conversions = {r[0]:r[2] for r in evidence.get("conversions",[])}
    computed = {r[0] for r in evidence.get("calculations",[])}
    retained = {r[0] for r in evidence.get("previous_work",[]) if r[1]=="Retained"}
    for row in report["fields"]:
        path = row["path"]
        if path in rejected:
            ask(path,"Correction",rejected[path]+" What should replace this response?")
        elif path in answered or path in internal or path in retained:
            continue
        elif path in conversions and path not in (options or {}).get("transforms",{}):
            label = conversions[path]
            if "code" in label:
                text = "Which codebook applies, and how should unknown codes be handled?"
            elif "date" in label.lower():
                text = "Which source date format and day/month order apply?"
            elif label.startswith(("Competing","Too many")):
                text = "Which upstream fields and operation produce this value?"
            else:
                text = "Which input units, formula and rounding policy apply?"
            ask(path,"Conversion",label+" observed. "+text)
        elif not row["candidates"]:
            ask(path,"No match","Which exact catalog key applies, or why should this field be excluded?")
        elif row.get("draft_blocker","").startswith("Absent in some"):
            ask(path,"Presence","When may this field be absent, and should the element be omitted or required?")
        elif row.get("draft_blocker","").startswith("Representation varies"):
            ask(path,"Representation","Which representation is canonical and how should other types be normalized?")
        elif row.get("draft_blocker","").startswith("Conflicting form"):
            ask(path,"Form",row["draft_blocker"]+". Check the source form, units and client code translation.")
        elif row.get("draft_blocker") == "Competing catalog contexts":
            ask(path,"Meaning","Which source form identifier and format distinguish these business contexts?")
        elif row.get("draft_blocker"):
            ask(path,"Meaning",row["draft_blocker"]+". Which business context and catalog key apply, or why exclude this field?")
        elif path in computed:
            ask(path,"Calculation","Which conditions, units and rounding rule govern this calculation?")
    for name in sorted(set(state.get("missing_facts",[]))):
        ask("$","Validation",f"What is the value and supporting evidence for {name}?")
    return result
