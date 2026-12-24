"""Identify a narrow, reviewable handoff without loading or executing client code."""
import ast
import re

from .common import LPAError, read_json


def python_sites(tree, imported=(), async_imported=(), assembly=False):
    # A matching name alone is insufficient. Require a local method declaration and
    # a single top-level return of an object assembled from a function parameter.
    from .frameworks import python_routes, dependency_types
    routes = python_routes(tree)
    adapters_by_type = {cls.name for cls in ast.walk(tree) if isinstance(cls, ast.ClassDef)
                        if any(isinstance(n, ast.FunctionDef) and n.name == "submit"
                               and len(n.args.args) == 2 and not n.args.kwonlyargs and not n.decorator_list for n in cls.body)}
    adapters_by_type.update(imported)
    async_types = {cls.name for cls in ast.walk(tree) if isinstance(cls, ast.ClassDef)
                   if any(isinstance(n, ast.AsyncFunctionDef) and n.name == "submit" and not n.decorator_list
                          and len(n.args.args) == 2 and not n.args.kwonlyargs for n in cls.body)}
    async_types.update(async_imported)
    calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)]
    functions = [("", n) for n in tree.body]
    functions.extend((cls.name + ".", fn) for cls in tree.body if isinstance(cls, ast.ClassDef) for fn in cls.body)
    for prefix, fn in functions:
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) or not fn.body:
            continue
        if fn.decorator_list and not routes.get(fn.lineno, {}).get("eligible"):
            continue
        awaited = isinstance(fn, ast.AsyncFunctionDef)
        contracts = (async_types - adapters_by_type) if awaited else (adapters_by_type - async_types)
        ret = fn.body[-1]
        if not isinstance(ret, ast.Return) or not isinstance(ret.value, ast.Name):
            continue
        if sum(isinstance(n, ast.Return) for n in ast.walk(fn)) != 1:
            continue
        params = {a.arg for a in fn.args.args}
        injected = dependency_types(tree,fn) if fn.lineno in routes else {}
        adapters = []
        for i, param in enumerate(fn.args.args):
            declared = isinstance(param.annotation, ast.Name) and param.annotation.id in contracts
            passed = not prefix and any(call.func.id == fn.name and len(call.args) > i
                         and isinstance(call.args[i], ast.Call) and isinstance(call.args[i].func, ast.Name)
                         and call.args[i].func.id in contracts for call in calls)
            if (injected[param.arg] in contracts if param.arg in injected else declared or passed):
                adapters.append(param.arg)
        if assembly:
            if adapters or any(isinstance(n, (ast.Yield, ast.YieldFrom)) for n in ast.walk(fn)):
                continue
            adapters = [""]
        elif len(adapters) != 1 or any(isinstance(n, ast.Name) and n.id in adapters for n in ast.walk(fn)):
            continue
        name = ret.value.id
        assignments = [s for s in fn.body if isinstance(s, ast.Assign) and len(s.targets) == 1
                       and isinstance(s.targets[0], ast.Name) and s.targets[0].id == name]
        if len(assignments) != 1:
            continue
        expr = assignments[0].value
        if isinstance(expr, ast.Await) and awaited:
            expr = expr.value
        if not isinstance(expr, (ast.Dict, ast.Call)):
            continue
        names = {n.id for n in ast.walk(expr) if isinstance(n, ast.Name)}
        if names & params:
            yield prefix + fn.name, ret.lineno, name, adapters[0], sorted(names & params), awaited


def node_sites(text, imported=()):
    # Conservative lexical subset. Refuse multiline literals, comments and nested
    # function declarations rather than treating their contents as a return site.
    if any(mark in text for mark in ("/*", "`", "\\\n", "\\\r")):
        return
    clean = re.sub(r"""'(?:\\.|[^'\\\n])*'|"(?:\\.|[^"\\\n])*"|//[^\n]*""",
                   lambda m: " " * len(m[0]), text)
    header = re.compile(r"^(?:export[ \t]+)?function[ \t]+(\w+)\(([^()\n]*)\)[ \t]*\{[ \t]*$", re.M)
    for fn in header.finditer(clean):
        end = clean.find("\n}", fn.end())
        if end < 0:
            continue
        body = clean[fn.end():end]
        if (body.count("{") != body.count("}") or re.search(r"\bfunction\b", body)
                or len(re.findall(r"\breturn\b", body)) != 1):
            continue
        params = re.fullmatch(r"\s*(\w+)(?:\s*:\s*\w+)?\s*,\s*(\w+)(?:\s*:\s*(\w+))?\s*", fn[2])
        if not params:
            continue
        source, adapter, contract = params.groups()
        if re.search(rf"\b{adapter}\b", body):
            continue
        if contract:
            if contract not in imported and not re.search(rf"\btype\s+{contract}\s*=\s*\{{\s*submit\s*:\s*\([^,)]+\)\s*=>", clean):
                continue
        elif not re.search(rf"\b{fn[1]}\s*\(\s*\w+\s*,\s*\{{\s*submit\s*:\s*\w+\s*=>", clean):
            continue
        ret = re.search(r"\n[ \t]+return[ \t]+([A-Za-z_]\w*);?\s*\Z", body)
        if not ret:
            continue
        name = ret[1]
        assignment = re.search(rf"\bconst\s+{name}\s*=\s*\{{([^{{}}\n]*)\}}", body)
        if assignment and re.search(rf"\b{source}\b", assignment[1]):
            yield fn[1], clean.count("\n", 0, fn.end() + ret.start()) + 2, name, adapter, [source], False


def find_sites(path, text, tree=None, imported=(), async_imported=()):
    sites = python_sites(tree, imported, async_imported) if tree is not None else node_sites(text, imported)
    lines = text.splitlines()
    result = []
    for function, number, name, adapter, params, awaited in sites:
        line = lines[number - 1].strip()
        if line not in {"return " + name, "return " + name + ";"}:
            continue
        if tree is None and sum(s.strip() == line for s in lines) != 1:
            continue
        result.append({"path": path, "function": function, "line": number, "replace_line": line,
                       "application": name, "submit": adapter + ".submit", "inputs": params, "await": awaited,
                       "basis": "Python AST and local submit declaration" if tree else "JS/TS declaration pattern"})
    return result


def scan(root, workflow_file=None, inventory=None, method=None):
    from .repository import inspect_repository
    report = inventory or inspect_repository(root)
    sites = [site for f in report["files"] for site in f.get("workflow_sites", [])
             if (not workflow_file or f["path"] == workflow_file) and (not method or site["function"] == method)]
    from .source_index import workflow_evidence
    partial = report["truncated"] or report["unreadable_sources"]
    selected = sites[0] if len(sites) == 1 and not partial else None
    assemblies = []
    for row in report["files"]:
        functions = row.get("symbols", {}).get("functions", [])
        for item in row.get("assembly_sites", []):
            if (workflow_file and item["path"] != workflow_file) or (method and item["function"] != method):
                continue
            if any(s["function"] == item["function"] for s in row.get("workflow_sites", [])):
                continue
            definitions = [f for f in functions if f["name"] == item["function"]]
            if len(definitions) == 1:
                fn = definitions[0]
                assemblies.append({**item, "calls":fn.get("calls", []), "route":fn.get("route"),
                                   "basis":"Returned projection from workflow parameters. Confirm the business action."})
    assembly = assemblies[0] if not (partial or sites) and len(assemblies)==1 else None
    evidence = workflow_evidence(report, selected or assembly)
    if assembly:
        # Give the owner an inspection checklist without manufacturing runtime samples.
        chain = evidence["call_chain"]
        reachable = {fn["path"] for fn in chain}
        callers = [{"path":f["path"],"function":fn["name"]} for f in report["files"]
                   for fn in f.get("symbols",{}).get("functions",[])
                   if any(call.get("path")==assembly["path"] and call.get("function")==assembly["function"]
                          for call in fn.get("local_calls",[]))]
        evidence["assembly_review"] = {
            "local_callers":callers, "caller_coverage":"Resolved local calls only. Check dynamic and external dispatch.",
            "projection_fields":sorted({t["output"] for t in evidence["field_traces"]}),
            "models":[{"file":f["path"],"name":m["name"],"fields":m.get("fields",[])}
                      for f in report["files"] if f["path"] in reachable
                      for m in f.get("symbols",{}).get("models",[]) if m.get("fields")],
            "observed":False, "requires":"Confirm method, output shape, units and ownership with authorized captures."}
    diagnostics = {f["path"]: f["parse_status"] for f in report["files"] if f.get("parse_status")}
    return {"diagnostics": diagnostics, "status": "PROPOSAL_AVAILABLE" if selected else "SELECT_WORKFLOW",
            "evidence": evidence,
            "assembly_candidates": assemblies, "assembly": assembly,
            "assembly_status": ("REVIEW_ASSEMBLY" if assembly else "SELECT_ASSEMBLY" if assemblies else "UNAVAILABLE"),
            "languages": report["languages"], "execution_performed": False,
            "candidates": sites, "selected": selected, "truncated": report["truncated"],
            "unreadable_sources": report["unreadable_sources"],
            "next": ("Supply --input with an authorized workflow output sample and --out outside the repository."
                     if selected else
                     "Confirm the assembly file and method. Use --capture-plan for a local-only preview." if assembly else
                     "Select --workflow-file and --workflow-method from candidates. Use a reviewed --plan for unsupported code.")}


def proposed_plan(root, workflow_file, site, supplied):
    from .repository import plan_changes, workflow_change
    if supplied:
        plan = read_json(supplied)
        # Rebuild the displayed diff from current source and proposed bytes. Do
        # not trust an imported diff, mode, or self-reported digest.
        changes = [{"path": f["path"], "content": f["after"]} for f in plan["files"]]
        rebuilt = plan_changes(root, changes, workflow_file)
        if rebuilt != plan:
            raise LPAError("Plan differs from current source or workflow. Regenerate with --workflow-file.")
        return rebuilt
    if not site:
        return None
    change = workflow_change(root, workflow_file, site["replace_line"], site["application"], site["submit"], site=site)
    return plan_changes(root, [change], workflow_file)
