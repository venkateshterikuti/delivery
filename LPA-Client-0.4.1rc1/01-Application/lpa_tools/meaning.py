"""Search the local workbook by weighted term, contextual and definition tokens.
Semantic hints are a separate, review-only channel. No aliases or client values are trained.
"""
from collections import Counter, defaultdict
from math import log

from .assistance import tokens
from .binding_generation import record_scope
from .approval import internal_sources


def terms(text):
    return {t.rstrip("s") if len(t)>4 and not t.endswith("ss") else t
            for t in tokens(text) if len(t)>2 and not t.isdigit()}


def meaning_evidence(catalog, suggestions, options, evidence):
    graph = options.get("application_graph")
    if not graph:
        return []
    documents, frequency, index = {}, Counter(), defaultdict(set)
    for field in catalog["fields"]:
        scope, _ = record_scope(field, graph)
        name = terms(field["term"])
        description = terms(field.get("definition","") or "")
        context = terms(field["context"])
        vocab = name | description | context
        frequency.update(vocab)
        documents[field["key"]] = field, name, description, context
        for word in vocab:
            index[scope,word].add(field["key"])
    weights = {word:log((len(documents)+1)/(n+1)) for word,n in frequency.items()}
    traces = defaultdict(list)
    for trace in evidence.get("traces", []):
        traces[trace["output"]].append(trace)
    special = internal_sources(options)
    results = []
    names = Counter(row["path"].split("/")[-1] for row in suggestions["fields"])
    for row in suggestions["fields"]:
        path = row["path"]
        if path in special or not row["draft_blocker"]:
            continue
        parts = path.split("/")
        scope = "/".join(parts[:len(parts)-parts[::-1].index("*")]) if "*" in parts else "$"
        leaf = parts[-1]
        local = terms(leaf)
        query = set(local)
        upstream = evidence.get("origins",{}).get(path,[])
        if len(upstream)==1:
            query |= terms(upstream[0].split("/")[-1])
        if len(traces[leaf])==1 and names[leaf]==1:
            trace = traces[leaf][0]
            query |= terms(trace.get("column","")) | terms(trace.get("member",""))
        parent = terms(" ".join(parts[1:-1]))
        keys = set().union(*(index[scope,w] for w in query))
        ranked = []
        for key in sorted(keys):
            f,name,description,context = documents[key]
            if f["uid"] in evidence.get("schema_exceptions",{}) or f["conditionality"]=="N/A":
                continue
            shared = query & (description | name)
            if not shared or not shared & description:
                continue
            # One common word (such as a data type) cannot establish a useful lead.
            if len(shared) == 1 and name != local and frequency[next(iter(shared))] > max(1,len(documents)**0.5):
                continue
            # Rarer words carry more information. Parent terms only break context ties.
            score = sum(weights[w]*(2 if w in name else 1) for w in sorted(shared))
            score += sum(weights[w] for w in sorted(parent & (context | name)))/2
            ranked.append((name != local,-score,key,sorted(shared),f))
        for _,_,key,words,field in sorted(ranked)[:3]:
            results.append([path,key,field["term"],field["context"],", ".join(words),
                            field["source"]["row"],field["definition"][:500]])
    return results
