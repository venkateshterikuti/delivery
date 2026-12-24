"""Explain ranking independently from approval. Only verified local history contributes."""
from collections import Counter, defaultdict
from pathlib import Path

from .approval import approval_id
from .common import LPAError, read_json
from .regression import compare


def learn(directories, draft, root, keys, config, inventory):
    from .runtime import Toolkit
    if not directories:
        return
    toolkit = Toolkit(config)
    votes = defaultdict(Counter)
    observed = set()
    evidence = draft["onboarding"]
    for directory in directories:
        result = compare(root,directory,keys,toolkit,inventory=inventory)
        profile = read_json(Path(directory)/"approved.json")
        identity = result["approval_id"]
        if (identity != approval_id(profile) or identity in observed or
                profile["client_id"] != draft["client_id"] or result["differences"]):
            raise LPAError("Use distinct current approvals for the same client and repository")
        observed.add(identity)
        prior = profile["onboarding"].get("review_fingerprints",{})
        for path,mark in evidence["review_fingerprints"].items():
            decision = profile["reviewed_sources"].get(path,{})
            if prior.get(path)==mark and decision.get("decision") in ("confirm","exclude"):
                votes[path][decision.get("field_key","exclude")] += 1
    evidence["learning_reviews"] = sorted(observed)
    evidence["history_leads"] = [[path, key, count, "Conflict" if len(choices)>1 else "Verify again"]
                                  for path,choices in sorted(votes.items()) for key,count in sorted(choices.items())]


def explain(report,evidence):
    """Separate observable support from the name rank. Never manufacture numeric probabilities."""
    by_path=defaultdict(set)
    for path,column,route,*_ in evidence.get("draft_lineage",[]):
        if column and route:
            by_path[path].add(column)
    conversions={r[0] for r in evidence.get("conversions",[])}
    verified={r[0] for r in evidence.get("conversion_rules",[])}
    history=defaultdict(set)
    for path,key,*_ in evidence.get("history_leads",[]):
        history[path].add(key)
    rows=[]
    for row in report["fields"]:
        path=row["path"]
        candidates=row["candidates"]
        if not candidates:
            continue
        best=candidates[0]
        factors=best["evidence"]
        support=("Traced to "+str(len(by_path[path]))+" columns" if by_path[path] else
                 "Source paired" if evidence.get("origins",{}).get(path) else "Untraced")
        transform=("Client rule supplied" if path in verified else
                   "Observed upstream" if path in conversions else best["transformation_review"])
        reasons=[]
        if history[path]:
            reasons.append("Earlier selections differ" if history[path]!={best["field_key"]} else "Earlier selection agrees")
        for other in candidates[1:]:
            gap=best["rank_score"]-other["rank_score"]
            reason=other["constraint"] or ("Equal support" if not gap else "Lower rank" if gap>0 else "Different name priority")
            reasons.append(other["field_key"]+" · "+reason)
        rows.append([path,best["field_key"],factors["name"],factors["type"],support,transform,
                     row["draft_blocker"] or "Verify proposal","\n".join(reasons)])
    return rows
