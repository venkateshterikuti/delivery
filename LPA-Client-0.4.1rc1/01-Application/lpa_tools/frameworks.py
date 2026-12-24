"""Read-only framework and field evidence. No routes, SQL text or client data are emitted."""
import ast
import re
from collections import defaultdict


def dotted(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = dotted(node.value)
        return base + "." + node.attr if base else ""
    return ""


def literal(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value.isidentifier():
        return node.value
    return ""


def python_routes(tree):
    aliases, routers = {}, set()
    for n in tree.body:
        if isinstance(n, ast.ImportFrom) and n.module and not n.level:
            for x in n.names:
                aliases[x.asname or x.name] = n.module + "." + x.name
        if isinstance(n, ast.Import):
            for x in n.names:
                aliases[x.asname or x.name] = x.name

    def resolve(node):
        head, dot, tail = dotted(node).partition(".")
        return aliases.get(head, "") + dot + tail

    writes = defaultdict(list)
    for n in tree.body:
        if isinstance(n, (ast.Assign, ast.AnnAssign)):
            for target in n.targets if isinstance(n, ast.Assign) else [n.target]:
                if isinstance(target, ast.Name):
                    writes[target.id].append(n.value)
    for key in writes:
        aliases.pop(key, None)
    for key, assignments in writes.items():
        expr = assignments[0]
        if len(assignments) == 1 and isinstance(expr, ast.Call) and resolve(expr.func) in (
                "fastapi.FastAPI", "fastapi.APIRouter"):
            routers.add(key)
    routes = {}
    for fn in tree.body:
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        found = []
        for dec in fn.decorator_list:
            if isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute) and dotted(dec.func.value) in routers:
                verb = dec.func.attr.upper()
                if verb in {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS", "API_ROUTE"}:
                    found.append(("FastAPI", verb))
            elif resolve(dec) in ("django.views.decorators.http.require_POST",
                                 "django.views.decorators.http.require_GET"):
                found.append(("Django", resolve(dec).split("_")[-1]))
        if found:
            framework, verb = found[0]
            routes[fn.lineno] = {"framework":framework, "verb":verb if len(found)==1 else "mixed",
                                 "eligible":len(fn.decorator_list)==1 and verb=="POST"}
    return routes


def python_model(cls):
    table, columns = "", []
    for n in cls.body:
        if not isinstance(n, (ast.Assign, ast.AnnAssign)):
            continue
        key = dotted(n.target if isinstance(n, ast.AnnAssign) else n.targets[0])
        if key == "__tablename__":
            table = literal(n.value)
        elif isinstance(n.value, ast.Call) and key.isidentifier():
            call = n.value
            token = dotted(call.func).split(".")[-1]
            col = ""
            if token in ("mapped_column", "Column") and call.args:
                col = literal(call.args[0])
            elif token.endswith("Field") or token == "ForeignKey":
                col = next((literal(k.value) for k in call.keywords if k.arg=="db_column"), "")
            if col:
                columns.append({"member":key, "column":col, "line":n.lineno})
    for meta in cls.body:
        if isinstance(meta, ast.ClassDef) and meta.name == "Meta":
            for n in meta.body:
                if isinstance(n, ast.Assign) and dotted(n.targets[0]) == "db_table":
                    table = literal(n.value)
    return {"table":table, "columns":columns}


def expression_steps(fn, expr):
    """Follow simple, unique local assignments and retain operation names only."""
    pending, seen, inputs, steps = [expr], set(), [], set()
    assignments = defaultdict(list)
    for node in ast.walk(fn):
        if isinstance(node, ast.Assign) and len(node.targets)==1 and isinstance(node.targets[0],ast.Name):
            assignments[node.targets[0].id].append(node.value)
    while pending:
        root = pending.pop()
        if id(root) in seen:
            continue
        seen.add(id(root))
        for n in ast.walk(root):
            if isinstance(n, ast.Name) and len(assignments[n.id])==1 and assignments[n.id][0].lineno < n.lineno:
                pending.append(assignments[n.id][0])
            if isinstance(n,ast.Attribute) and isinstance(n.value,ast.Name) and n.value.id in {a.arg for a in fn.args.args}:
                inputs.append(n)
            if isinstance(n,ast.BinOp):
                steps.add(type(n.op).__name__)
            if isinstance(n,ast.IfExp):
                steps.add("conditional")
            if isinstance(n,ast.Call):
                method = n.func.attr if isinstance(n.func,ast.Attribute) else dotted(n.func)
                if method.isidentifier():
                    steps.add(method)
    return inputs, sorted(steps)


def python_projections(fn):
    """Direct object to dictionary projections and simple explicit SQL aliases only."""
    result = []
    for node in ast.walk(fn):
        if isinstance(node, ast.Dict):
            for key, expr in zip(node.keys, node.values):
                dest = literal(key)
                if not dest or isinstance(expr,(ast.Dict,ast.List,ast.ListComp,ast.DictComp)):
                    continue
                reads, steps = expression_steps(fn,expr)
                for read in reads:
                    result.append({"output":dest,"receiver":read.value.id,"member":read.attr,
                                   "line":read.lineno,"basis":"direct" if expr is read else "expression input",
                                   "operations":steps,"assignment_line":key.lineno})
        if isinstance(node, ast.Call) and dotted(node.func).endswith(".execute") and node.args:
            query = node.args[0]
            if isinstance(query, ast.Constant) and isinstance(query.value, str):
                match = re.fullmatch(r"\s*SELECT\s+([\w,\s]+?)\s+FROM\s+(\w+)\s*;?\s*", query.value, re.I)
                if match:
                    for item in match[1].split(","):
                        pair = re.fullmatch(r"\s*(\w+)\s+AS\s+(\w+)\s*", item, re.I)
                        if pair:
                            result.append({"output":pair[2], "table":match[2], "column":pair[1],
                                           "line":query.lineno})
    return result


def attributes(node):
    from .managed_source import children, name, text
    for group in children(node):
        if group.type in ("modifiers", "attribute_list"):
            for item in children(group):
                if item.type in ("marker_annotation", "annotation", "attribute"):
                    yield name(item), text(item)


def managed_route(node, cls, language, imports):
    modules = {i["module"] for i in imports}
    java = language == "java"
    package = "org.springframework.web.bind.annotation" if java else "Microsoft.AspNetCore.Mvc"
    controller = any(k.split(".")[-1] in {"RestController","Controller","ApiController","Route","RequestMapping"}
                     for k,_ in attributes(cls))
    verbs = []
    route_only = False
    for attr, _ in attributes(node):
        key = attr.split(".")[-1].removesuffix("Attribute")
        if not java and key=="Route":
            route_only = True
            continue
        if (java and key.endswith("Mapping")) or (not java and (key.startswith("Http") or key in
                ("Route","AcceptVerbs","NonAction"))):
            known = (attr == package + "." + key or (attr == key and (
                bool({package+"."+key,package+".*"} & modules) if java else package in modules)))
            verb = key.removesuffix("Mapping") if java else key.removeprefix("Http")
            verbs.append(verb.upper() if known else "unknown")
    if not verbs and not controller and not route_only:
        return None
    return {"framework":"Spring MVC" if java else "ASP.NET Core",
            "verb":verbs[0] if len(verbs)==1 else "unspecified or mixed", "eligible":verbs==["POST"]}


def managed_mapping(node, attribute):
    for key, value in attributes(node):
        if key.split(".")[-1].removesuffix("Attribute") == attribute:
            match = re.search(r'\(\s*(?:name\s*=\s*)?"([A-Za-z_]\w*)"\s*[,)]', value)
            if match:
                return match[1]
    return ""


def field_traces(paths, chain):
    """Corroborate named projections against local models and unambiguous declared tables."""
    tables = defaultdict(list)
    for path, symbols in paths.items():
        for table in symbols.get("tables", []):
            for col in table["fields"]:
                tables[table["name"], col["name"]].append(path)
    traces = []
    for fn in chain:
        info = paths[fn["path"]]
        for projection in fn.get("projections", []):
            trace = {"path":fn["path"], "function":fn["name"], **projection}
            if "receiver" in trace:
                typ = fn["parameter_types"].get(trace["receiver"])
                local = [(trace.get("type_source",fn["path"]), typ.rsplit(".",1)[-1] if typ else None)]
                if fn.get("managed") and not trace.get("type_source"):
                    local = []
                local.extend((i["resolved"],i["name"]) for i in info["imports"]
                             if i.get("alias")==typ and i.get("resolved"))
                models = [(p,m) for p,name in local for m in paths[p].get("models", []) if m["name"]==name]
                if len(models)==1:
                    source, model = models[0]
                    cols = [c for c in model.get("columns",[]) if c["member"]==trace["member"]]
                    if len(cols)==1:
                        if cols[0].get("configuration"):
                            trace["configuration"]=cols[0]["configuration"]
                        trace.update(model=model["name"], declaration=source, table=model["table"],
                                     column=cols[0]["column"], declaration_line=cols[0]["line"])
            hits = tables.get((trace.get("table"),trace.get("column")), [])
            if len(hits)==1:
                trace["schema"] = hits[0]
            traces.append(trace)
    return traces



def managed_projection(node):
    """Only direct member assignments, never infer which overload of a getter ran."""
    from .managed_source import field, name, text
    left, right = field(node,"left"), field(node,"right")
    direct = ("field_access","member_access_expression")
    if not left or not right or left.type not in direct or right.type not in direct:
        return None
    receiver = text(field(right,"object") or field(right,"expression"))
    member = name(right) or text(field(right,"field"))
    output = name(left) or text(field(left,"field"))
    if all(k.isidentifier() for k in (receiver,member,output)):
        return {"receiver":receiver, "member":member, "output":output, "line":node.start_point.row+1,
                "basis":"assignment input"}
    return None


def dependency_types(tree, fn):
    """FastAPI dependencies declared by type. Resolve imported aliases without invoking providers."""
    modules, providers = {}, defaultdict(list)
    for node in tree.body:
        if isinstance(node,ast.ImportFrom) and not node.level:
            for item in node.names:
                modules[item.asname or item.name] = f"{node.module}.{item.name}"
        if isinstance(node,ast.Import):
            for item in node.names:
                modules[item.asname or item.name] = item.name
        if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)):
            providers[node.name].append(dotted(node.returns))
    def resolve(node):
        head,dot,tail = dotted(node).partition(".")
        return modules.get(head,"")+dot+tail
    result = {}
    defaults = dict(zip(reversed(fn.args.args),reversed(fn.args.defaults)))
    for arg in fn.args.args:
        annotation, marker = arg.annotation,defaults.get(arg)
        if isinstance(annotation,ast.Subscript) and resolve(annotation.value) in ("typing.Annotated","typing_extensions.Annotated"):
            if not isinstance(annotation.slice,ast.Tuple) or len(annotation.slice.elts)!=2 or marker is not None:
                continue
            annotation, marker = annotation.slice.elts
        if not isinstance(marker,ast.Call) or resolve(marker.func)!="fastapi.Depends":
            continue
        provider = marker.args[0] if marker.args else next((kw.value for kw in marker.keywords if kw.arg=="dependency"),None)
        typ = dotted(annotation)
        if provider is not None:
            name = dotted(provider)
            returns = providers.get(name,[])
            if not name or (returns and (len(returns)!=1 or returns[0]!=typ)):
                result[arg.arg] = ""
                continue
        result[arg.arg] = typ if typ.isidentifier() else ""
    return result
