"""Evaluate draft eligibility against independently assigned labels. No model fitting or approvals."""
from collections import Counter
from .common import LPAError, digest
from .approval import internal_sources
from .assistance import suggest_mappings
from .binding_generation import binding_options, draft_candidate
from .binding_evidence import schema_exceptions, scoped_suggestions


def evaluate(dataset, catalog, schema):
    if not isinstance(dataset,list) or not dataset:
        raise LPAError("Supply labeled client groups")
    exceptions = schema_exceptions(catalog,schema)
    known = {f["uid"] for f in catalog["fields"]}
    groups, samples, reports = set(), set(), []
    totals = Counter()
    for case in dataset:
        if (not isinstance(case,dict) or not {"group","sample","labels"} <= case.keys()
                or not isinstance(case["sample"],dict) or not isinstance(case["labels"],dict)):
            raise LPAError("Supply a group, sample object and field labels")
        name, sample, labels = case["group"],case["sample"],case["labels"]
        if (not isinstance(name,str) or not name.strip() or name.strip().casefold() in groups
                or digest(sample) in samples):
            raise LPAError("Provide distinct groups and samples")
        groups.add(name.strip().casefold())
        samples.add(digest(sample))
        initial = suggest_mappings(sample,catalog)
        options = binding_options(sample,initial,case.get("options",{}))
        if not options.get("application_graph"):
            raise LPAError("Resolve the relationship graph before measuring field mapping")
        report = scoped_suggestions(sample,catalog,initial,options,{},exceptions)
        internal = internal_sources(options)
        rows = {r["path"]:r for r in report["fields"] if r["path"] not in internal}
        if not rows or set(labels)!=set(rows) or any(
                uid is not None and (not isinstance(uid,str) or uid not in known) for uid in labels.values()):
            raise LPAError("Label each nonstructural field once with a catalog UID or null")
        counts = Counter()
        review = []
        for path,row in rows.items():
            expected = labels[path]
            best = row["candidates"][0]["uid"] if row["candidates"] else None
            chosen = draft_candidate(row)
            counts["fields"] += 1
            counts["mappable"] += expected is not None
            counts["unmatched"] += expected is None
            counts["no_candidate"] += best is None
            counts["top_correct"] += expected is not None and expected == best
            counts["drafted"] += chosen
            counts["correct"] += chosen and expected == best
            counts["wrong_key"] += chosen and expected is not None and expected != best
            counts["false_match"] += chosen and expected is None
            counts["abstained_mappable"] += not chosen and expected is not None
            if (not chosen and expected is not None) or (chosen and expected != best):
                review.append({"path":path, "expected_uid":expected, "top_uid":best,
                               "reason":row["draft_blocker"] or "Incorrect draft"})
        totals.update(counts)
        reports.append({"group":name, **measures(counts), "review":review})
    return {"dataset_id":digest(dataset),"catalog_id":catalog["catalog_id"],"groups":reports,
            "overall":measures(totals),"review_required":True,"auto_approved":0}


def measures(counts):
    result = dict(counts)
    for key,a,b in (("draft_precision","correct","drafted"), ("draft_coverage","drafted","fields"),
                    ("correct_mappable_coverage","correct","mappable"),("top_accuracy","top_correct","mappable"),
                    ("unmatched_false_match_rate","false_match","unmatched")):
        result[key] = round(counts[a]/counts[b],6) if counts[b] else None
    return result
