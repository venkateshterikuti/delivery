"""Resolve declared DTO boundaries inside an inventory. No service discovery or client execution."""
from collections import defaultdict, deque

from .common import LPAError, digest
from .frameworks import field_traces


def trace_services(inventory, evidence, contract):
    # A consumer reads a parameter member, a producer assigns an output.
    # Only the client can say those two contracts are the same message.
    if not isinstance(contract, list) or not contract:
        raise LPAError("Supply a nonempty list of service field connections")
    paths = {r["path"]: r.get("symbols", {}) for r in inventory["files"]}
    functions = defaultdict(list)
    for path, info in paths.items():
        for fn in info.get("functions", []):
            functions[path,fn["name"]].append(fn)
    projections_used = {}
    incoming = {}
    for link in contract:
        if not isinstance(link,dict) or set(link)!={"producer","consumer"}:
            raise LPAError("Each service connection needs a producer and consumer")
        for k,size in (("producer",3),("consumer",4)):
            ref = link[k]
            if (not isinstance(ref,list) or len(ref)!=size or
                    not all(isinstance(x,str) and x for x in ref) or len(functions[tuple(ref[:2])])!=1):
                raise LPAError("Missing or ambiguous service endpoint in repository inventory")
        key = tuple(link["consumer"])
        if key in incoming:
            raise LPAError("Multiple proposed producers for one consumer member")
        incoming[key] = tuple(link["producer"])
    indexed = {}
    def projections(pair):
        if pair not in indexed:
            fn, = functions[pair]
            indexed[pair] = field_traces(paths,[dict(fn,path=pair[0])])
        return indexed[pair]

    # Follow only reachable consumer reads, never guess a join from matching names.
    queue = deque()
    for t in evidence["field_traces"]:
        if "receiver" in t:
            queue.append((t,t["output"],()))
    used, rows, visited = set(), set(), set()
    edges = defaultdict(set)
    while queue:
        t, dest, trail = queue.popleft()
        key = t["path"],t["function"],t["receiver"],t["member"]
        if key not in incoming:
            continue
        if key in trail:
            raise LPAError("Cyclic service field connection")
        if (key,dest) in visited:
            continue
        visited.add((key,dest))
        used.add(key)
        producer = incoming[key]
        sources = [s for s in projections(producer[:2]) if s["output"]==producer[2]]
        if not sources or len({s.get("assignment_line",s["line"]) for s in sources})!=1:
            raise LPAError("Service output lacks a unique visible projection")
        projections_used[key] = sources
        for src in sources:
            rows.add((dest,len(trail)+1,*key,*producer,src["line"],src.get("member",""),
                      ", ".join(src.get("operations",[])),src.get("table",""),src.get("column",""),src.get("schema","")))
            if "receiver" in src:
                next_key = src["path"],src["function"],src["receiver"],src["member"]
                if next_key in incoming:
                    edges[key].add(next_key)
                queue.append((src,dest,trail+(key,)))
    if used!=incoming.keys():
        raise LPAError("A declared service consumer is not reachable from the selected workflow")
    # Converging routes can reach an already visited node before traversing a cycle.
    from graphlib import TopologicalSorter, CycleError
    try:
        tuple(TopologicalSorter(edges).static_order())
    except CycleError:
        raise LPAError("Cyclic service field connection") from None
    return {"contract_id":digest(contract),"connections":len(used),"rows":[list(row) for row in sorted(rows)],
            "projections":[{"consumer":list(k),"source":src} for k in sorted(projections_used)
                           for src in projections_used[k]]}


def glossary_current(profile):
    from .common import read_json
    glossary = profile.get("onboarding",{}).get("glossary_source")
    if glossary:
        try:
            return digest(read_json(glossary["file"]))==glossary["identity"]
        except (OSError,KeyError,ValueError):
            return False
    return True


def observations_current(profile):
    from .common import read_json
    observed = profile.get("onboarding",{}).get("observation_set")
    if not observed:
        return True
    try:
        return digest([read_json(p) for p in observed["files"]]) == observed["identity"]
    except (OSError, KeyError, ValueError, LPAError):
        return False


def forms_current(profile):
    from .common import read_json
    source = profile.get("onboarding",{}).get("form_source")
    if not source:
        return True
    try:
        return digest(read_json(source["file"])) == source["identity"]
    except (OSError, KeyError, ValueError):
        return False


def contract_current(profile):
    if not forms_current(profile):
        raise LPAError("Client form metadata changed or missing. Obtain fresh client approval")
    if not observations_current(profile):
        raise LPAError("Upstream observations changed or missing. Obtain fresh client approval")
    from .common import read_json
    if not glossary_current(profile):
        raise LPAError("Client glossary changed or missing. Obtain fresh client approval")
    services = profile.get("onboarding",{}).get("services")
    if not services:
        return True
    try:
        from pathlib import Path
        snapshot = Path(profile["mapping_review"]["workbook_path"]).with_name("service-contract.json")
        return all(digest(read_json(file))==services["contract_id"] for file in (snapshot,services["contract_path"]))
    except (OSError,ValueError):
        return False


def candidates(chain):
    """Suggest only a unique reachable writer and reader of a specific declared DTO member."""
    writers = defaultdict(set)
    readers = {}
    for fn in chain:
        if not fn.get("managed"):
            continue
        location = fn["path"],fn["name"]
        returned = fn.get("return_declaration")
        for p in fn["projections"]:
            if returned and p.get("destination") and p["destination"]==fn.get("returned_local"):
                writers[(*returned,p["output"])].add((*location,p["output"]))
            if p.get("type_source"):
                typ = fn["parameter_types"][p["receiver"]].rsplit(".",1)[-1]
                readers[(*location,p["receiver"],p["member"])]=p["type_source"],typ,p["member"]
    leads = []
    for consumer, key in sorted(readers.items()):
        if len(writers[key])==1:
            producer, = writers[key]
            if producer[:2]!=consumer[:2]:
                leads.append({"consumer":list(consumer),"producer":list(producer)})
    return leads
