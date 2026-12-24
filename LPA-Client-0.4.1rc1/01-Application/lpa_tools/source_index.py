"""Bounded static evidence for local modules, models, call sites and declared SQL relationships."""
import ast
from . import business_flow
from .frameworks import python_routes, python_model, python_projections, field_traces
import posixpath
import re
from collections import defaultdict, deque
from pathlib import PurePosixPath


def python_index(tree):
    from .relationships import python_links
    routes = python_routes(tree)
    imports, models, functions = [], [], []
    for node in tree.body:
        if isinstance(node, ast.ImportFrom):
            imports.extend({"module": "." * node.level + (node.module or ""), "name": a.name,
                            "alias": a.asname or a.name} for a in node.names)
        if isinstance(node, ast.Import):
            imports.extend({"module": a.name, "name": "", "alias": a.asname or a.name} for a in node.names)
        if isinstance(node, ast.ClassDef):
            fields = [{"name": n.target.id, "type": " ".join(t.id for t in ast.walk(n.annotation) if isinstance(t, ast.Name))[:120], "line": n.lineno}
                      for n in node.body if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name)]
            methods = [n for n in node.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
            models.append({**python_model(node),"bases":[base.id for base in node.bases if isinstance(base,ast.Name)], "relationships":python_links(node,tree), "name": node.name, "line": node.lineno, "fields": fields,
                           "methods": [n.name for n in methods],
                           "async_submit": any(n.name == "submit" and isinstance(n, ast.AsyncFunctionDef)
                                               and len(n.args.args) == 2 and not n.args.kwonlyargs
                                               and not n.decorator_list for n in methods),
                           "accepts_submit": any(n.name == "submit" and isinstance(n, ast.FunctionDef)
                                                 and len(n.args.args) == 2 and not n.args.kwonlyargs
                                                 and not n.decorator_list for n in methods)})
            functions.extend(function(n, node.name + ".") for n in methods)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            from .frameworks import dependency_types
            info = function(node,"")
            injected = dependency_types(tree,node) if node.lineno in routes else {}
            info["parameter_types"].update({k:v for k,v in injected.items() if v})
            functions.append({**info,"route":routes.get(node.lineno),"dependencies":injected})
    from .orm_details import python_details
    return {"orm_details":python_details(tree),"imports": imports, "models": models, "functions": functions}


def function(fn, prefix):
    calls, reads = [], set()
    for node in ast.walk(fn):
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                calls.append(node.func.id)
            elif isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name):
                calls.append(node.func.value.id + "." + node.func.attr)
        if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant):
            if isinstance(node.slice.value, str) and node.slice.value.isidentifier():
                reads.add(node.slice.value)
        if isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Load):
            reads.add(node.attr)
    types = {a.arg: a.annotation.id for a in fn.args.args if isinstance(a.annotation, ast.Name)}
    return {"flow":business_flow.python_flow(fn),"projections":python_projections(fn), "parameter_types": types, "name": prefix + fn.name, "line": fn.lineno, "calls": sorted(set(calls)),
            "accesses": sorted(reads), "async": isinstance(fn, ast.AsyncFunctionDef)}


def node_index(text):
    # This index is informational. Lexical hits never supply loan facts or SQL queries.
    imports, models, functions = [], [], []
    text = re.sub(r'/\*.*?\*/|//[^\n]*', lambda m: "\n" * m[0].count("\n"), text, flags=re.S)
    for m in re.finditer(r"""(?m)^\s*import\s+(?:type\s+)?\{([^}]+)\}\s+from\s+['"]([.][\w./-]+)['"]""", text):
        for item in m[1].split(","):
            names = item.strip().removeprefix("type ").split(" as ")
            if names[0]:
                imports.append({"module": m[2], "name": names[0], "alias": names[-1]})
    clean = re.sub(r"""'(?:\\.|[^'\\\n])*'|"(?:\\.|[^"\\\n])*"|\x60[^\x60]*\x60""",
                   lambda m: " " * len(m[0]), text)
    for m in re.finditer(r"\b(?:interface|type)\s+(\w+)\s*=?\s*\{([^{}]+)\}", clean):
        fields = [{"name": f[1], "type": f[2].strip()[:120]} for f in
                  re.finditer(r"(\w+)\??\s*:\s*([^,;\n]+)", m[2])]
        models.append({"name": m[1], "line": clean.count("\n", 0, m.start()) + 1, "fields": fields,
                       "accepts_submit": bool(re.search(r"\bsubmit\s*:\s*\([^,)]+\)\s*=>", m[2]))})
    for m in re.finditer(r"(?m)^(?:export\s+)?(async\s+)?function\s+(\w+)\s*\([^)]*\)[^{]*\{", clean):
        end = clean.find("\n}", m.end())
        body = clean[m.end():end if end >= 0 else len(clean)]
        functions.append({"name": m[2], "line": clean.count("\n", 0, m.start()) + 1, "async": bool(m[1]),
                          "calls": sorted(set(re.findall(r"\b(\w+(?:\.\w+)?)\s*\(", body))),
                          "accesses": sorted(set(re.findall(r"\.(\w+)", body)))})
    return {"imports": imports, "models": models, "functions": functions}


def sql_index(text):
    """Only simple unquoted CREATE TABLE definitions. Ignore literals, DML and comments."""
    text = re.sub(r"/\*.*?\*/|--[^\n]*|'(?:''|[^'])*'", " ", text, flags=re.S)
    tables = []
    for m in re.finditer(r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?([\w.]+)\s*\(([^;]*)\)\s*;", text, re.I):
        fields, links = [], []
        for spec in re.split(r",(?![^()]*\))", m[2]):
            field = re.match(r"\s*(\w+)\s+(\w+)", spec)
            if field and field[1].upper() not in {"FOREIGN","PRIMARY","CHECK","UNIQUE","CONSTRAINT"}:
                fields.append({"name": field[1], "type": field[2]})
            ref = re.search(r"REFERENCES\s+([\w.]+)\s*\(\s*(\w+(?:\s*,\s*\w+)*)\s*\)", spec, re.I)
            fk = re.search(r"FOREIGN\s+KEY\s*\(\s*(\w+(?:\s*,\s*\w+)*)\s*\)", spec, re.I)
            if ref and field and (fk or field[1].upper() not in {"FOREIGN", "CONSTRAINT"}):
                sources = [s.strip() for s in fk[1].split(",")] if fk else [field[1]]
                targets = [s.strip() for s in ref[2].split(",")]
                if len(sources) == len(targets):
                    links.append({"column": ", ".join(sources), "table": ref[1], "references": ", ".join(targets)})
        tables.append({"name": m[1], "fields": fields, "foreign_keys": links})
    from .joins import statements
    return {"sql_flow":business_flow.sql_flow(text),"tables": tables,"joins":statements(text)}


def link_modules(records, root):
    """Resolve imports only against inventoried paths. Never follow external dependencies."""
    by_path = {r["path"]: r for r in records}
    modules = defaultdict(list)
    for path in by_path:
        base = str(PurePosixPath(path).with_suffix(""))
        modules[base].append(path)
    for path, row in by_path.items():
        info = row.get("symbols", {})
        bindings = {}
        for imp in info.get("imports", []):
            mod = imp["module"]
            if row.get("language") == "python":
                level = len(mod) - len(mod.lstrip("."))
                base = posixpath.dirname(path) if level else ""
                name = posixpath.normpath(posixpath.join(base, "../" * max(0, level-1), mod[level:].replace(".", "/")))
                choices = [name, name + "/__init__"]
                # Running a Python entry script can make its own directory an import root.
                # Retain both candidates, so a conflicting repository-level module blocks inference.
                if not level and posixpath.dirname(path):
                    sibling = posixpath.join(posixpath.dirname(path), name)
                    choices.extend([sibling, sibling + "/__init__"])
            else:
                name = posixpath.normpath(posixpath.join(posixpath.dirname(path), mod))
                if name.endswith((".js", ".ts", ".mjs", ".mts")):
                    name = posixpath.splitext(name)[0]
                choices = [name, name + "/index"]
            targets = [p for key in choices for p in modules[key] if by_path[p].get("language") == row.get("language")]
            if len(targets) == 1:
                imp["resolved"] = targets[0]
                bindings[imp["alias"]] = (targets[0], imp["name"])
        local = {f["name"] for f in info.get("functions", [])}
        for fn in info.get("functions", []):
            edges = []
            for call in fn["calls"]:
                name, _, method = call.partition(".")
                if method:
                    name = fn.get("parameter_types", {}).get(name, name)
                dest, symbol = bindings.get(name, (path, name))
                if name == "self" and "." in fn["name"]:
                    symbol = fn["name"].split(".")[0]
                target = ".".join(filter(None, [symbol, method]))
                if target in (local if path == dest else {f["name"] for f in by_path[dest]["symbols"]["functions"]}):
                    edges.append({"path": dest, "function": target})
            fn["local_calls"] = edges
        if bindings and "workflow_sites" in row and not row.get("parse_status"):
            from .workflow_discovery import find_sites
            adapters = {name for name, (dest, symbol) in bindings.items()
                        if any(m["name"] == symbol and m.get("accepts_submit")
                               for m in by_path[dest].get("symbols", {}).get("models", []))}
            async_adapters = {name for name, (dest, symbol) in bindings.items()
                              if any(m["name"] == symbol and m.get("async_submit")
                                     for m in by_path[dest].get("symbols", {}).get("models", []))}
            if adapters or async_adapters:
                from .common import file_hash, LPAError
                from .repository import safe_path
                source = safe_path(root, path)
                if file_hash(source) != row["sha256"]:
                    raise LPAError("Source changed during inspection")
                text = source.read_text(encoding="utf-8")
                tree = ast.parse(text) if row.get("language") == "python" else None
                row["workflow_sites"] = find_sites(path, text, tree, adapters, async_adapters)


def workflow_evidence(report, site):
    paths = {r["path"]: r.get("symbols", {}) for r in report["files"]}
    queue = deque([(site["path"], site["function"])]) if site else deque()
    seen, chain = set(), []
    while queue:
        key = queue.popleft()
        if key in seen:
            continue
        seen.add(key)
        path, name = key
        for fn in paths[path].get("functions", []):
            if fn["name"] == name:
                chain.append({"path": path, **fn})
                queue.extend((edge["path"], edge["function"]) for edge in fn["local_calls"])
    routes = [{"path":p,"function":f["name"],"line":f["line"],**f["route"]} for p,s in paths.items()
              for f in s.get("functions", []) if f.get("route")]
    from .service_lineage import candidates
    from .joins import join_evidence
    dependencies = [[fn["path"],fn["name"],param,typ or "Unresolved"] for fn in chain
                    for param,typ in sorted(fn.get("dependencies",{}).items())]
    from .dependency_graph import graph
    return {"business_flow":business_flow.report(paths,chain),"graph":graph(report,site),"joins":join_evidence(paths),"dependencies":dependencies,"service_candidates":candidates(chain), "routes":routes, "field_traces":field_traces(paths, chain), "call_chain": chain, "model_count": sum(len(x.get("models", [])) for x in paths.values()),
            "tables": [{"path": path, **t} for path, x in paths.items() for t in x.get("tables", [])],
            "resolved_imports": sum("resolved" in i for x in paths.values() for i in x.get("imports", [])),
            "limits": "Static local declarations only. Dynamic dispatch, SQL execution and external services are not inferred."}


def source_references(inventory, evidence, paths, origins):
    """Show exact identifier occurrences, with no effect on confidence or authority."""
    def names(path):
        return {p.replace("~1", "/").replace("~0", "~") for p in path.split("/")[1:] if p != "*"}
    requested = {name for path in paths for p in origins.get(path, []) + [path] for name in names(p)}
    index = defaultdict(list)
    def record(name, description):
        if name in requested:
            index[name].append(description)
    for fn in evidence["call_chain"]:
        for name in fn["accesses"]:
            record(name, f'{fn["path"]} L{fn["line"]} {fn["name"]} reads {name}')
    for row in inventory["files"]:
        symbols = row.get("symbols", {})
        for model in symbols.get("models", []):
            for c in model.get("columns", []):
                desc = f'{row["path"]} L{c["line"]} {model["name"]}.{c["member"]} -> {model["table"]}.{c["column"]}'
                for k in {c["column"], c["member"]}:
                    record(k, desc)
            for f in model["fields"]:
                record(f["name"], f'{row["path"]} L{f.get("line",model["line"])} {model["name"]}.{f["name"]} ({f["type"]})')
        for table in symbols.get("tables", []):
            for f in table["fields"]:
                record(f["name"], f'{row["path"]} {table["name"]}.{f["name"]} ({f["type"]})')
            for fk in table["foreign_keys"]:
                for column in fk["column"].split(", "):
                    record(column, f'{row["path"]} {table["name"]}.{fk["column"]} -> {fk["table"]}.{fk["references"]}')
    references = []
    for path in sorted(paths):
        observed = set().union(*(names(p) for p in origins.get(path, []) + [path]))
        hits = sorted(observed & index.keys())
        if hits:
            for name in hits:
                references.append([path, name, len(index[name]), "\n".join(index[name][:5])])
    return references
