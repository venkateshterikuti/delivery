"""Use independent evidence from the same source object. Never infer units or record links."""
from collections import defaultdict

from .assistance import context_tokens, tokens


def corroborate(records, specs, claims, values, special):
    """A snapshot prevents circular support and makes results independent of traversal order."""
    branches = defaultdict(set)
    for spec in specs.values():
        branches[spec["term"]].update(context_tokens(spec["parent"]))
    anchors = defaultdict(list)
    contexts = defaultdict(set)
    for row in records:
        path = row["path"]
        if path in special:
            continue
        parent = path.rsplit("/", 1)[0]
        exact = [c for c in row["candidates"] if c["evidence"]["name"] >= 54]
        if len(exact) != 1:
            continue
        candidate = exact[0]
        contexts[parent].add(candidate["context"])
        if (not row["draft_blocker"] and candidate["evidence"]["name"] == 60
                and claims[candidate["field_key"]] == 1):
            anchors[parent].append((path, candidate["field_key"]))

    for row in records:
        path = row["path"]
        parent, leaf = path.rsplit("/", 1)
        if (parent == "$" or len(contexts[parent]) != 1 or not anchors[parent]
                or row["draft_blocker"] not in ("Competing catalog contexts",
                                                "Verify workbook form label, meaning and units",
                                                "Insufficient name or scope evidence")):
            continue
        exact = [c for c in row["candidates"] if c["evidence"]["name"] >= 52]
        label = row["draft_blocker"] == "Verify workbook form label, meaning and units"
        if label:
            chosen = row["candidates"][0]
            if (not chosen.get("form_lead") or chosen["context"] not in contexts[parent] or exact
                    or any(c["term"] == chosen["term"] and c["constraint"] for c in row["candidates"])):
                continue
            exact = [chosen]
            needed = 1
        elif row["draft_blocker"] == "Competing catalog contexts":
            # No primary/alias defaults, selector guesses, or competition between different terms.
            if (len(exact) < 2 or len({c["context"] for c in exact}) != len(exact)
                    or len({c["term"] for c in exact}) != 1
                    or any(c["constraint"] or c["evidence"]["name"] != 60 for c in exact)):
                continue
            matches = [c for c in exact if c["context"] in contexts[parent]]
            if len(matches) != 1:
                continue
            chosen = matches[0]
            # An explicit source branch naming another catalog ancestor outweighs proximity.
            source = context_tokens(parent)
            branch = context_tokens(specs[chosen["field_key"]]["parent"])
            if any(source & (context_tokens(specs[c["field_key"]]["parent"]) - branch)
                   for c in exact if c is not chosen):
                continue
            needed = 2
        else:
            if (len(exact) != 1 or row["types"] != ["boolean"]
                    or exact[0]["format"] != "Boolean" or exact[0]["constraint"]
                    or tokens(leaf) | {"indicator"} != tokens(exact[0]["term"].split(":")[-1])):
                continue
            chosen = exact[0]
            needed = 1

        key = chosen["field_key"]
        container = specs[key]["parent"]
        if label and context_tokens(parent) & (branches[chosen["term"]] - context_tokens(container)):
            continue
        if any("[" in specs[c["field_key"]]["parent"] for c in exact) or claims[key] != 1:
            continue
        support = sorted(k for p, k in anchors[parent] if p != path and
                         specs[k]["parent"] == container and values[p].keys() == values[path].keys())
        if len(support) < needed:
            continue
        others = [c for c in row["candidates"] if c not in exact and not c["constraint"]]
        # Preserve the ordinary ten-point margin over unrelated candidates.
        if any(c["rank_score"] > chosen["rank_score"] - 10 for c in others):
            continue
        for c in exact:
            if c is not chosen:
                c.update(excluded_context=True, constraint="Different catalog section from verified siblings")
        if label:
            chosen["evidence"]["name"] = 52
        chosen["evidence"]["context"] = 5
        chosen["rank_score"] = min(100, sum(chosen["evidence"].values()))
        chosen["confidence_basis"] = chosen["confidence_basis"].replace("root scope", "verified sibling context")
        chosen["confidence_basis"] += ". Same catalog parent as " + ", ".join(support)
        row["candidates"].remove(chosen)
        row["candidates"].insert(0, chosen)
        row["margin"] = chosen["rank_score"] - max(c["rank_score"] for c in others) if others else None
        row["draft_blocker"] = ""
