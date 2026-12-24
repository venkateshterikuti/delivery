"""Advisory fallback. Never modify the primary ranking, a draft or a client decision."""
from collections import Counter, defaultdict

from .approval import internal_sources
from .assistance import tokens
from .binding_evidence import sample_check
from .binding_generation import record_scope
from .lineage import columns
from .requirements import compile_requirements
from .semantics import words


def review_leads(samples, catalog, report, options, evidence):
    graph = options.get("application_graph") or evidence.get("partial_structure")
    if not graph:
        return []
    internal = internal_sources(dict(options, application_graph=graph))
    fields = {f["key"]: f for f in catalog["fields"]}
    index = defaultdict(list)
    for spec in compile_requirements(catalog)["fields"]:
        field = fields[spec["field_key"]]
        if field["conditionality"] == "N/A" or spec["uid"] in evidence["schema_exceptions"]:
            continue
        scope, _ = record_scope(field, graph)
        index[scope].append(spec)
    observed = [columns(s) for s in samples]
    leaves = Counter(r["path"].split("/")[-1] for r in report["fields"])
    traces = defaultdict(list)
    for t in evidence.get("traces", []):
        traces[t["output"]].append(t)
    held = []
    for row in report["fields"]:
        path = row["path"]
        if path in internal or not row.get("draft_blocker") or any(path not in c for c in observed):
            continue
        if path in options.get("transforms", {}) or len(row["types"]) != 1:
            continue
        if row["types"][0] in {"object", "array", "null"}:
            continue
        scope = path.rsplit("/*/", 1)[0] + "/*" if "/*/" in path else "$"
        leaf = path.rsplit("/", 1)[1]
        exclude = {c["field_key"] for c in row["candidates"] if c.get("excluded_context") or c.get("constraint")}
        source = traces[leaf] if leaves[leaf] == 1 else []
        related = {t.get(k) for t in source for k in ("model", "member", "column", "table") if t.get(k)}
        related.update(p.split("/")[-1] for p in evidence.get("origins", {}).get(path, []))
        ops = sorted({op for t in source for op in t.get("operations", [])})
        # Deduplicate repeated words in the workflow and database trace.
        upstream = tokens(" ".join(sorted(related))) - tokens(leaf)
        ranked = []
        for spec in index[scope]:
            key = spec["field_key"]
            if key in exclude:
                continue
            field = fields[key]
            target = field["term"].split(":")[-1]
            name = tokens(target)
            form = field.get("form_field_reference") or ""
            definition = field.get("definition") or ""
            alias = leaf.lower()
            initialism = any(len(seq) >= 3 and alias == "".join(s[0] for s in seq)
                             for seq in (words(target), words(form)))
            shared = tokens(leaf) & (name | tokens(form))
            trace = upstream & (name | tokens(definition))
            enum = bool(spec["enums"]) and spec["format"].startswith("Enumerated")
            # Only within a verified repeating scope can a unique compatible date or
            # amount be informative. Format alone never establishes a binding.
            typed = scope != "$" and spec["format"].split()[0] in {"Amount", "Date"}
            if not (initialism or shared or trace or enum or typed):
                continue
            if any(sample_check(c[path], row["types"], spec, {})[0] for c in observed):
                continue
            facts = []
            if initialism:
                facts.append("initials")
            if shared:
                facts.append("name or form " + ", ".join(sorted(shared)))
            if trace:
                facts.append("source " + ", ".join(sorted(trace)))
            if enum:
                facts.append("permitted code set")
            if ops:
                facts.append("check calculation " + ", ".join(ops))
            rank = (initialism, bool(trace & name), enum, len(shared & name), len(trace), len(shared))
            ranked.append((rank, key, target, facts, spec["format"]))
        if not ranked:
            continue
        ranked.sort(key=lambda item: item[0], reverse=True)
        best = ranked[0][0]
        ties = [entry for entry in ranked if entry[0] == best]
        if len(ties) > 3 or (len(ties) > 1 and not any(best)):
            continue
        for _, key, target, facts, fmt in sorted(ties):
            if not any(best) and len(ranked) != 1:
                continue
            basis = " / ".join(facts) or "unique compatible format in collection"
            state = "Provisional relationships" if not options.get("application_graph") else "Verify context"
            held.append([path, basis, "Advisory only", target, key,
                         f"{state} · {fmt} · check ownership, units and meaning across {len(samples)} capture(s)"])
    return held
