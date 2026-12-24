"""Local TF-IDF retrieval over code declarations and scoped catalog definitions."""
from collections import Counter, defaultdict
from math import log, sqrt

from .approval import internal_sources
from .binding_generation import record_scope
from .meaning import terms


def features(text):
    result=Counter()
    for word in sorted(terms(text)):
        result[word]+=1
        if len(word)>=4:
            bounded="^"+word+"$"
            result.update("#"+bounded[i:i+3] for i in range(len(bounded)-2))
    return result


class Index:
    """Sparse cosine nearest neighbors. IDF is fitted anew on the local corpus."""
    def __init__(self,documents):
        counts=Counter()
        for doc in documents.values():
            counts.update(doc.keys())
        self.weights={k:log((1+len(documents))/(1+n))+1 for k,n in counts.items()}
        self.postings=defaultdict(list)
        for key,doc in documents.items():
            for token,value in self.vector(doc).items():
                self.postings[token].append((key,value))

    def vector(self,doc):
        vec={k:(1+log(n))*self.weights[k] for k,n in sorted(doc.items()) if k in self.weights and n}
        norm=sqrt(sum(v*v for v in vec.values()))
        return {k:v/norm for k,v in vec.items()}

    def neighbors(self,query,allowed=None):
        scores=Counter()
        overlap=defaultdict(set)
        for token,weight in self.vector(query).items():
            for key,value in self.postings[token]:
                if allowed is None or key in allowed:
                    scores[key]+=weight*value
                    if not token.startswith("#"):
                        overlap[key].add(token)
        return [(key,round(score,5),sorted(overlap[key])) for key,score in
                sorted(scores.items(),key=lambda p:(-p[1],p[0])) if overlap[key]]


def related_modules(inventory,site,analysis):
    if not site:
        return []
    docs={}
    for row in inventory["files"]:
        info=row.get("symbols",{})
        symbols=[f["name"] for f in info.get("functions",[])]
        for fn in info.get("functions",[]):
            symbols.extend(fn.get("accesses",[]))
            symbols.extend(t["output"] for t in fn.get("projections",[]))
        for m in info.get("models",[]):
            symbols.extend([m["name"],m.get("table","")])
            symbols.extend(c["name"] for c in m["fields"])
        for t in info.get("tables",[]):
            symbols.extend([t["name"],*(c["name"] for c in t["fields"])])
        if symbols:
            docs[row["path"]]=features(" ".join(filter(None,symbols)))
    query=Counter()
    for path in analysis["workflow_dependencies"]:
        query.update(docs.get(path,{}))
    if not query:
        return []
    others=docs.keys()-analysis["workflow_dependencies"].keys()
    return [[p,s,", ".join(words[:8])] for p,s,words in Index(docs).neighbors(query,others)[:10]]


def mapping_leads(catalog,report,options,evidence):
    graph=options.get("application_graph")
    if not graph:
        return []
    blocked=internal_sources(options)
    docs,scopes,labels={},defaultdict(set),{}
    for field in catalog["fields"]:
        if str(field["uid"]) in evidence.get("schema_exceptions",{}) or field["conditionality"]=="N/A":
            continue
        key=field["key"]
        scope,_=record_scope(field,graph)
        scopes[scope].add(key)
        labels[key]=field["term"]
        doc=features(field["term"])
        doc.update(features(field.get("definition") or ""))
        docs[key]=doc
    model=Index(docs)
    traces=defaultdict(set)
    for t in evidence.get("traces",[]):
        traces[t["output"]].update(t.get(k,"") for k in ("member","model","table","column"))
    for r in evidence.get("services",{}).get("rows",[]):
        traces[r[0]].update([r[7],r[8],r[10],r[12],r[13]])
    counts=Counter(r["path"].split("/")[-1] for r in report["fields"])
    results=[]
    for row in report["fields"]:
        path=row["path"]
        if path in blocked or not row.get("draft_blocker"):
            continue
        leaf=path.split("/")[-1]
        scope=path.rsplit("/*/",1)[0]+"/*" if "/*/" in path else "$"
        context={p.split("/")[-1] for p in evidence.get("origins",{}).get(path,[])}
        if counts[leaf]==1:
            context.update(traces[leaf])
        context.discard("")
        context.discard(None)
        query=features(leaf)
        query.update(features(" ".join(sorted(context))))
        excluded={c["field_key"] for c in row["candidates"] if c.get("constraint")}
        # One generic word in a definition or a suffix such as Amount is weak evidence.
        # Require corroboration from a trace, a full term or multiple shared words.
        context_words=terms(" ".join(sorted(context)))
        shown=0
        for key,score,shared in model.neighbors(query,scopes[scope]-excluded):
            name=terms(labels[key])
            if len(shared)<2 and not (set(shared)&context_words&name or name==terms(leaf)):
                continue
            results.append([path,key,labels[key],score,", ".join(shared),", ".join(sorted(context))[:360]])
            shown+=1
            if shown==3:
                break
    return results
