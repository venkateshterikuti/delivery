"""Join static projection evidence to actual scoped binding pointers, without copying values."""
from collections import Counter, defaultdict

from .gaps import scoped_sources
from .requirements import selectors


def lineage(profile, catalog, evidence):
    fields={f["key"]:f for f in catalog["fields"]}
    sources=defaultdict(list)
    for name,paths in scoped_sources(profile,bound_only=True).items():
        for path in paths:
            sources[path].append(profile["mappings"][name])
    names=Counter(path.rsplit("/",1)[-1] for path in evidence["shape"])
    traces=defaultdict(list)
    for trace in evidence.get("traces",[]):
        traces[trace["output"]].append(trace)
    services=defaultdict(list)
    for row in evidence.get("services",{}).get("rows",[]):
        services[row[0]].append(row)
    converters=defaultdict(set)
    for file,line,model,kind,member,target,column,converter in evidence.get("orm_details",[]):
        if converter:
            converters[file,model,member].add(converter)
    def column(trace):
        if not all(trace.get(k) for k in ("schema","table","column")):
            return ""
        return f'{trace["schema"]} · {trace["table"]}.{trace["column"]}'
    def operations(trace):
        key=trace.get("configuration",trace.get("declaration")),trace.get("model"),trace.get("member")
        return sorted(converters[key])+trace.get("operations",[])
    rows=[]
    for path in sorted(sources):
        leaf=path.rsplit("/",1)[-1]
        group=traces[leaf]
        assignments={(t["path"],t["function"],t.get("assignment_line",t["line"])) for t in group}
        ambiguous=names[leaf]>1 or len(assignments)>1
        inputs=[]
        if not ambiguous:
            for t in group:
                point=f'{t["path"]} L{t["line"]} · {t["function"]}.{leaf}'
                ops=operations(t)
                # Follow declared producer chains by exact file, function and receiver member.
                queue=[(t,point,ops,1)]
                seen=set()
                while queue:
                    src,route,steps,hop=queue.pop()
                    token=src["path"],src["function"],src.get("receiver"),src.get("member")
                    if token in seen:
                        continue
                    seen.add(token)
                    links=[r for r in services[leaf] if r[1]==hop and tuple(r[2:6])==token]
                    if not links:
                        inputs.append((column(src),route,steps))
                    for r in links:
                        prev=f"{r[6]} L{r[9]} · {r[7]}.{r[8]} → {route}"
                        hits=[p for p in traces[r[8]] if (p["path"],p["function"],p["line"],p.get("member",""))==
                              (r[6],r[7],r[9],r[10])]
                        if len(hits)==1:
                            queue.append((hits[0],prev,operations(hits[0])+steps,hop+1))
                        else:
                            source=f"{r[14]} · {r[12]}.{r[13]}" if all(r[12:15]) else ""
                            inputs.append((source,prev,([r[11]] if r[11] else [])+steps))
        if not inputs:
            inputs=[("", "", [])]
        for binding in sorted(sources[path],key=lambda b:b["field_key"]):
            f=fields[binding["field_key"]]
            for source,route,steps in inputs:
                status=("Runtime" if path.startswith("$/__lpa/") else "Ambiguous projection" if ambiguous
                        else "Static column lead" if source else "Column unresolved" if route else "Projection unresolved")
                rows.append([path,source,route," → ".join(steps),binding.get("transform","identity"),
                             f["key"],selectors(f)["select"],status])
    return rows


def direct_columns(evidence):
    """Match exact declaration identities only, with no expression or converter in the chain."""
    paths = defaultdict(list)
    for path in evidence["shape"]:
        paths[path.rsplit("/",1)[-1]].append(path)
    traces = defaultdict(list)
    for trace in evidence.get("traces", []):
        traces[trace["output"]].append(trace)
    producers = defaultdict(list)
    for item in evidence.get("services", {}).get("projections", []):
        producers[tuple(item["consumer"])].append(item["source"])
    converters = {(file,model,member) for file,_,model,_,member,_,_,converter
                  in evidence.get("orm_details",[]) if converter}
    destinations = defaultdict(list)
    for leaf, group in traces.items():
        if len(group) != 1 or len(paths[leaf]) != 1:
            continue
        trace, = group
        seen = set()
        while True:
            token = trace["path"],trace["function"],trace.get("receiver"),trace.get("member")
            model = trace.get("configuration",trace.get("declaration")),trace.get("model"),trace.get("member")
            if (token in seen or model in converters or trace.get("operations")
                    or trace.get("basis") not in (None,"direct","assignment input")):
                break
            seen.add(token)
            upstream = producers[token]
            if not upstream:
                if all(trace.get(k) for k in ("schema","table","column")):
                    destinations[trace["table"],trace["column"]].append(paths[leaf][0])
                break
            if len(upstream) != 1 or trace.get("column"):
                break
            trace, = upstream
    return {column:group[0] for column,group in destinations.items() if len(group)==1}
