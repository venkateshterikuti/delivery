"""Catalog-derived abbreviation leads and explicit client terminology. No value inference."""
import re
from .assistance import tokens
from .common import LPAError


def words(text):
    text = re.sub(r"([A-Z])([A-Z][a-z])",r"\1 \2",text)
    return re.findall("[a-z0-9]+",re.sub(r"([a-z0-9])([A-Z])",r"\1 \2",text).lower())


def abbreviation(name, term):
    """Require every word, in order, or the full initialism. Leads never imply a transform."""
    parts, target = words(name), words(term.split(":")[-1])
    if len(target)<2 or not parts or parts==target:
        return False
    if len(parts)==1:
        return len(target)>=3 and parts[0]=="".join(w[0] for w in target)
    def matches(a,b):
        if a==b:
            return True
        if len(a)<2 or len(a)>=len(b) or not b.startswith(a[0]):
            return False
        if b.startswith(a):
            return len(a)>=3
        consonants = b[0]+re.sub("[aeiou]","",b[1:])
        if a==consonants:
            return True
        # Only contract to a subsequence anchored at both ends.
        rest=iter(b[1:-1])
        return len(a)>=3 and a[-1]==b[-1] and all(c in rest for c in a[1:-1])
    return len(parts)==len(target) and all(matches(a,b) for a,b in zip(parts,target))


def validate(glossary,paths):
    if not isinstance(glossary,dict) or not set(glossary)<=paths or any(
            not isinstance(v,str) or len(v)>160 or not tokens(v) or
            not re.fullmatch(r"[\w .:-]+",v) for v in glossary.values()):
        raise LPAError("Glossary entries require observed field pointers and plain expanded terms")


def leads(catalog, suggestions, options):
    from .binding_generation import record_scope
    from .approval import internal_sources
    graph=options.get("application_graph")
    if not graph:
        return []
    special=internal_sources(options)
    glossary=options.get("glossary",{})
    if set(glossary)&set(special):
        raise LPAError("Glossary cannot redefine structural or lifecycle fields")
    index={}
    for f in catalog["fields"]:
        scope,_=record_scope(f,graph)
        index.setdefault(scope,[]).append(f)
    rows=[]
    by_key = {f["key"]:f for f in catalog["fields"]}
    for r in suggestions["fields"]:
        path=r["path"]
        if path in special:
            continue
        declared = options.get("form_fields",{}).get(path)
        if declared or r["draft_blocker"] == "Competing catalog contexts":
            for candidate in r["candidates"]:
                field = by_key[candidate["field_key"]]
                ids = (field.get("form_field_id") or "").strip()
                if not ids or ids.lower() == "n/a":
                    continue
                supplied = declared and declared["id"] in [part.strip() for part in ids.split("|")]
                if not supplied and candidate["evidence"]["name"] < 52:
                    continue
                title = field.get("form_field_reference") or field["context"]
                rows.append([path, ids, "Client form" if supplied else "Workbook form",
                             field["term"], field["key"], title + " · " + candidate["format"]])
        if not r["draft_blocker"] and path not in glossary:
            continue
        scope=path.rsplit("/*/",1)[0]+"/*" if "/*/" in path else "$"
        leaf=path.rsplit("/",1)[-1]
        expansion=glossary.get(path)
        hits=[f for f in index.get(scope,[]) if
              (tokens(expansion)==tokens(f["term"].split(":")[-1]) if expansion else abbreviation(leaf,f["term"]))]
        if not hits and expansion:
            raise LPAError("Client glossary term has no matching catalog field in the observed record scope")
        for f in hits:
            rows.append([path,expansion or leaf,"Client glossary" if expansion else "Abbreviation",
                         f["term"],f["key"],"Multiple contexts" if len(hits)>1 else r["draft_blocker"] or "Verify draft"])
    return rows
