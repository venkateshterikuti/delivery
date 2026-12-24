"""Conservative evidence across independent applications. Never concatenate borrowers or money."""
from collections import defaultdict
from copy import deepcopy

from .approval import internal_sources
from .applicants import bind_graph
from .assistance import confidence_tier
from .binding_evidence import scoped_suggestions
from .mapping import MISSING, resolve


def union_report(reports):
    shapes, rows = defaultdict(set), {}
    for report in reports:
        for path, kinds in report["shape"].items():
            shapes[path].update(kinds)
        for row in report["fields"]:
            path = row["path"]
            if path not in rows:
                rows[path] = {**deepcopy(row), "observations":0}
            rows[path]["observations"] += row["observations"]
    for path, row in rows.items():
        row["types"] = sorted(shapes[path])
    return {**reports[0], "shape":{k:sorted(v) for k,v in sorted(shapes.items())},
            "fields":[rows[k] for k in sorted(rows)]}


def compare_samples(samples, reports, catalog, options, evidence):
    for sample in samples[1:]:
        if options and options["application_graph"]:
            bind_graph(deepcopy(sample), options["application_graph"], resolve, MISSING)
    if options:
        reports = [scoped_suggestions(sample, catalog, report, options,
                                      evidence.get("origins", {}) if i == 0 else {}, evidence["schema_exceptions"])
                   for i, (sample, report) in enumerate(zip(samples, reports, strict=True))]
    if len(samples) == 1:
        return reports[0]
    result = union_report(reports)
    all_rows = [{r["path"]:r for r in report["fields"]} for report in reports]
    special = internal_sources(options or {})
    competing = defaultdict(set)
    for rows in all_rows:
        for path, row in rows.items():
            if row["candidates"] and not row["draft_blocker"] and row["candidates"][0]["confidence_score"] >= 80:
                competing[row["candidates"][0]["field_key"]].add(path)
    summary = []
    for row in result["fields"]:
        path = row["path"]
        present = [rows[path] for rows in all_rows if path in rows]
        candidates = [r["candidates"][0] for r in present if r["candidates"]]
        keys = {c["field_key"] for c in candidates}
        reason = ""
        if len(present) != len(samples):
            reason = "Absent in some samples. Review optionality"
        elif len(row["types"]) != 1:
            reason = "Representation varies across samples"
        elif len(keys)>1:
            reason = "Samples suggest different catalog keys"
        elif any(len(competing[k])>1 for k in keys):
            reason = "Competing source paths across samples"
        elif len(candidates)!=len(samples) or any(r["draft_blocker"] for r in present):
            reason = next((r["draft_blocker"] for r in present if r["draft_blocker"]), "No consistent match")
        elif any(c["confidence_score"] < 80 for c in candidates):
            reason = "Insufficient score in some samples"
        if path in special:
            reason = "Review " + special[path] + " use"
        row["draft_blocker"] = reason
        if candidates and row["candidates"]:
            best = row["candidates"][0]
            score = min(c["confidence_score"] for c in candidates)
            if reason:
                score = min(score,79)
            best.update(confidence_score=score, confidence_tier=confidence_tier(score),
                        confidence_basis=best["confidence_basis"] + ". Minimum across samples")
        summary.append([path, len(present), len(samples), ", ".join(row["types"]),
                        ", ".join(sorted(keys)), reason or "Consistent draft. Verify meaning"])
    evidence["sample_evidence"] = summary
    return result
