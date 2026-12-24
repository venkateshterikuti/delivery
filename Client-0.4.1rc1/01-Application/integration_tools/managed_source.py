"""Static declaration and typed handoff discovery for Java and C#.

Only the local syntax tree and declarations in the inventory are evidence.
No class loading, annotation processing, project evaluation or client builds.
"""
from collections import Counter, defaultdict
from functools import lru_cache
from .frameworks import attributes, managed_route, managed_mapping, managed_projection
import re


@lru_cache(maxsize=2)
def grammar(language):
    from tree_sitter import Language
    if language == "java":
        import tree_sitter_java as lib
    else:
        import tree_sitter_c_sharp as lib
    return Language(lib.language())


def parse(language, code):
    from tree_sitter import Parser
    return Parser(grammar(language)).parse(code).root_node


def text(node):
    return node.text.decode("utf-8") if node is not None else ""


def field(node, key):
    return node.child_by_field_name(key)


def name(node):
    return text(field(node, "name"))


def kind(node):
    return re.sub(r"\s+", "", text(field(node, "type") or field(node, "returns")))


def children(node):
    return node.named_children if node is not None else []


def descendants(node):
    stack = [node]
    while stack:
        current = stack.pop()
        yield current
        stack.extend(reversed(children(current)))


def params(node):
    args = field(node, "parameters") or next((n for n in children(node) if n.type == "parameter_list"), None)
    return {name(n): kind(n) for n in children(args) if name(n)}


def modifiers(node):
    return {word for n in children(node) if n.type in ("modifier", "modifiers")
            for word in text(n).split()}


def receiver_call(node):
    if node.type == "method_invocation":
        return text(field(node, "object")), name(node)
    fn = field(node, "function")
    if fn is not None and fn.type == "member_access_expression":
        return text(field(fn, "expression")), name(fn)
    return "", text(fn)


def describe_method(owner, node, lines, receivers):
    args = params(node)
    body = field(node, "body")
    flags = modifiers(node)
    method = {"managed":True, "projections":[], "name": owner + "." + name(node), "line": node.start_point.row + 1,
              "parameter_types": args, "returns": kind(node), "async": "async" in flags,
              "by_reference": any(modifiers(n) & {"ref","in","out","params"} for n in children(field(node,"parameters"))),
              "instance": not flags.intersection({"static", "private", "protected"}),
              "calls": [], "accesses": [], "local_calls": []}
    if body is None:
        return method
    calls, reads, uses = set(), set(), set()
    returns, unsupported = [], False
    from .business_flow import managed_flow
    method["flow"] = managed_flow(body)
    method["projections"] = list(calculation_inputs(body,args))
    exits = [children(n) for n in descendants(body) if n.type=="return_statement"]
    if len(exits)==1 and len(exits[0])==1 and exits[0][0].type=="identifier":
        method["returned_local"] = text(exits[0][0])
    for n in descendants(body):
        if n.type in ("method_invocation", "invocation_expression"):
            receiver, member = receiver_call(n)
            receiver = receiver.removeprefix("this.")
            if member.isidentifier() and (not receiver or receiver.isidentifier()):
                calls.add((receiver + "." if receiver else "") + member)
        if n.type in ("member_access_expression", "field_access"):
            reads.add(name(n) or text(field(n, "field")))
        if n.type == "identifier":
            uses.add(text(n))
        if n.type == "return_statement":
            returns.append(n)
        if n.type in ("lambda_expression", "local_function_statement", "yield_statement",
                      "class_declaration", "preproc_if"):
            unsupported = True
    method.update(calls=sorted(calls), accesses=sorted(reads - {""}))
    if unsupported or len(returns) != 1 or returns[0].parent != body:
        return method
    ret = returns[0]
    if len(children(ret)) != 1 or children(ret)[0].type != "identifier":
        return method
    value = text(children(ret)[0])
    row = ret.start_point.row
    if row >= len(lines) or lines[row].strip() != f"return {value};":
        return method
    # Accept a single local initialized by a call or construction using workflow data.
    variables = [v for stmt in children(body) if stmt.type in ("local_variable_declaration","local_declaration_statement")
                 for v in descendants(stmt) if v.type == "variable_declarator" and name(v) == value]
    if len(variables) != 1:
        return method
    var = variables[0]
    expr = field(var, "value") or children(var)[-1]
    awaited = expr.type == "await_expression"
    if awaited:
        expr = children(expr)[-1]
    if expr.type not in {"method_invocation","invocation_expression","object_creation_expression"}:
        return method
    arguments = field(expr, "arguments")
    if not arguments:
        return method
    inputs = sorted({text(n) for n in descendants(arguments) if n.type == "identifier"} & args.keys())
    # Also allow direct top-level field initialization on the new local DTO.
    # A read, method call, alias or reassignment is still an unresolved use.
    writes = 0
    for statement in children(body):
        if statement.type != "expression_statement" or len(children(statement)) != 1:
            continue
        assignment = children(statement)[0]
        if assignment.type != "assignment_expression" or not managed_projection(assignment):
            continue
        left = field(assignment, "left")
        if text(field(left,"object") or field(left,"expression")) == value:
            writes += 1
    if not inputs or sum(n.type == "identifier" and text(n) == value for n in descendants(body)) != 2+writes:
        return method
    available = {} if "static" in flags else dict(receivers)
    available.update(args)
    producer = receiver_call(expr) if expr.type != "object_creation_expression" else None
    method["handoff"] = {"producer":producer, "awaited":awaited, "line":row+1, "application":value, "inputs":inputs, "local_type":kind(var.parent),
                         "receivers":{r:t for r,t in available.items() if r not in uses and t}}
    return method


def index_source(code, language):
    root = parse(language, code)
    if root.has_error:
        raise ValueError("Unsupported or incomplete syntax")
    lines = code.decode("utf-8").splitlines()
    namespace, imports, models, methods = "", [], [], []
    members = children(root)
    for node in members:
        if node.type in ("namespace_declaration", "file_scoped_namespace_declaration", "package_declaration"):
            namespace = name(node) or text(children(node)[-1])
        if node.type in ("import_declaration", "using_directive"):
            value = re.sub(r"^(?:global\s+)?(?:import|using)\s+", "", text(node)).rstrip(";").strip()
            if re.fullmatch(r"[\w.]+\*?", value):
                imports.append({"module": value})
    spaces = [n for n in members if n.type == "namespace_declaration"]
    if len(spaces) > 1:
        raise ValueError("Multiple namespace blocks need manual review")
    if spaces:
        members = children(field(spaces[0], "body"))
    for node in members:
        if node.type not in ("class_declaration","interface_declaration","record_declaration","struct_declaration"):
            continue
        owner = name(node)
        fields = [{"name":k, "type":v, "line":node.start_point.row+1} for k,v in params(node).items()]
        body = children(field(node, "body"))
        columns = []
        receivers, injected = {}, set()
        modules={i["module"] for i in imports}
        spring="org.springframework.beans.factory.annotation"
        primary=params(node) if language=="csharp" and node.type=="class_declaration" else {}
        for member in body:
            column = managed_mapping(member, "Column")
            if column:
                keys = [name(member)] if member.type == "property_declaration" else [
                    name(v) for v in descendants(member) if v.type=="variable_declarator"]
                columns.extend({"member":key,"column":column,"line":member.start_point.row+1} for key in keys if key)
            if member.type == "property_declaration":
                fields.append({"name":name(member),"type":kind(member),"line":member.start_point.row+1})
            if member.type == "field_declaration":
                for v in descendants(member):
                    if v.type == "variable_declarator" and name(v):
                        fields.append({"name":name(v),"type":kind(v.parent),"line":v.start_point.row+1})
                        if "static" not in modifiers(member):
                            receivers[name(v)] = kind(v.parent)
                            if language=="java" and any(
                                a==spring+".Autowired" or (a=="Autowired" and
                                modules & {spring+".Autowired",spring+".*"}) for a,_ in attributes(member)):
                                injected.add(name(v))
        for ctor in (n for n in body if n.type == "constructor_declaration"):
            arguments = params(ctor)
            for n in descendants(ctor):
                if n.type == "assignment_expression":
                    dest = text(field(n, "left")).removeprefix("this.")
                    src = text(field(n, "right"))
                    if dest in receivers and arguments.get(src) == receivers[dest]:
                        injected.add(dest)
        receivers = {k:v for k,v in receivers.items() if k in injected}
        receivers.update({k:v for k,v in primary.items() if k not in {f["name"] for f in fields[len(primary):]}})
        functions = [describe_method(owner, m, lines, receivers) for m in body if m.type == "method_declaration"]
        for fn,m in zip(functions, (n for n in body if n.type=="method_declaration")):
            fn["dependencies"] = {k:v for k,v in receivers.items() if k not in fn["parameter_types"]}
            route = managed_route(m,node,language,imports)
            if route:
                fn["route"] = route
                if not route["eligible"]:
                    fn.pop("handoff",None)
        methods.extend(functions)
        from .relationships import managed_links
        bases = sorted({text(v) for group in children(node) if group.type in ("super_interfaces","base_list","superclass")
                        for v in descendants(group) if v.type in ("identifier","type_identifier")})
        models.append({"bases":bases,"relationships":managed_links(body,fields,language,modules),"table":managed_mapping(node,"Table"),"columns":columns,"name":owner, "kind":node.type, "fields":fields, "line":node.start_point.row+1,
                       "methods":[m["name"] for m in functions], "injected":receivers})
    from .orm_details import managed_details
    return {"orm_details":managed_details(root,language,{i["module"] for i in imports}),
            "namespace":namespace,"imports":imports,"models":models,"functions":methods}


def link_sources(rows):
    """Resolve local types within each language. Ambiguous types and overloads stay unresolved."""
    types = defaultdict(list)
    for row in rows:
        symbols = row["symbols"]
        for model in symbols["models"]:
            types[row["language"], symbols["namespace"], model["name"]].append((row, model))

    def lookup(row, token):
        info = row["symbols"]
        space, _, symbol = token.rpartition(".")
        spaces = {space} if space else {info["namespace"]}
        if not space:
            for item in info["imports"]:
                value = item["module"]
                if row["language"] == "csharp":
                    spaces.add(value)
                elif value.rsplit(".",1)[-1] in (symbol, "*"):
                    spaces.add(value.rpartition(".")[0])
        hits = [pair for ns in spaces for pair in types.get((row["language"],ns,symbol), ())]
        return hits[0] if len(hits) == 1 else (None, None)

    def signature(row, token):
        dest, model = lookup(row, token)
        if dest:
            return (dest["path"], model["name"])
        if token in {"String", "string", "int", "long", "decimal", "double", "bool", "boolean"}:
            return ("builtin", token)
        return None

    def local_method(row, owner, scope, receiver, method):
        receiver = receiver.removeprefix("this.")
        token = scope.get(receiver, receiver) if receiver and receiver != "this" else owner
        dest, cls = lookup(row, token)
        if not dest:
            return None, None
        matches = [f for f in dest["symbols"]["functions"] if f["name"] == cls["name"] + "." + method]
        return (dest, matches[0]) if len(matches) == 1 else (None, None)

    for row in rows:
        info = row["symbols"]
        language = row["language"]
        for imp in info["imports"]:
            if language == "java" and not imp["module"].endswith("*"):
                dest, _ = lookup(row, imp["module"])
                if dest:
                    imp["resolved"] = dest["path"]
        type_links = set()
        def add_type(symbol, token):
            for word in re.findall(r"[A-Za-z_][\w.]*",token):
                dest, model = lookup(row, word)
                if dest and dest["path"]!=row["path"]:
                    type_links.add((dest["path"],symbol+" → "+model["name"]))
        for item in info["models"]:
            for member in item["fields"]:
                add_type(item["name"]+"."+member["name"],member["type"])
        for item in info["functions"]:
            for token in [item["returns"], *item["parameter_types"].values()]:
                add_type(item["name"], token)
        info["type_links"] = [list(edge) for edge in sorted(type_links)]
        counts = Counter(fn["name"] for fn in info["functions"])
        for fn in info["functions"]:
            owner = fn["name"].split(".")[0]
            model = next(m for m in info["models"] if m["name"] == owner)
            scope = {**model["injected"], **fn["parameter_types"]}
            returned = signature(row,fn["returns"])
            if returned and returned[0]!="builtin":
                fn["return_declaration"] = list(returned)
            for projection in fn["projections"]:
                dest, _ = lookup(row, scope[projection["receiver"]])
                if dest:
                    projection["type_source"] = dest["path"]
            for call in fn["calls"]:
                receiver, _, member = call.rpartition(".")
                dest, called = local_method(row, owner, scope, receiver, member)
                if dest:
                    fn["local_calls"].append({"path":dest["path"],"function":called["name"]})
            site = fn.pop("handoff", None)
            if not site or counts[fn["name"]] != 1:
                continue
            output = fn["returns"]
            if fn["async"]:
                match = re.fullmatch(r"(?:ValueTask|Task)<(.+)>", output)
                if not match:
                    continue
                output = match[1]
            shape = signature(row, output)
            if not shape:
                continue
            producer, awaited = site.pop("producer"), site.pop("awaited")
            if site["local_type"] == "var":
                if not producer:
                    continue
                origin, called = local_method(row, owner, scope, *producer)
                if not origin:
                    continue
                returned = called["returns"]
                if awaited:
                    match = re.fullmatch(r"(?:ValueTask|Task)<(.+)>", returned)
                    if not match:
                        continue
                    returned = match[1]
                if signature(origin, returned) != shape:
                    continue
            elif signature(row, site["local_type"]) != shape:
                continue
            choices = []
            for receiver, token in site.pop("receivers").items():
                dest, cls = lookup(row, token)
                if not dest or cls["kind"] != "interface_declaration":
                    continue
                expected = "submit" if language == "java" else ("SubmitAsync" if fn["async"] else "Submit")
                target = cls["name"] + "." + expected
                matches = [m for m in dest["symbols"]["functions"] if m["name"] == target]
                if (len(matches) != 1 or len(matches[0]["parameter_types"]) != 1
                        or not matches[0]["instance"] or matches[0].get("by_reference")):
                    continue
                contract = matches[0]
                result = contract["returns"]
                if fn["async"]:
                    match = re.fullmatch(r"(?:ValueTask|Task)<(.+)>", result)
                    if not match:
                        continue
                    result = match[1]
                if signature(dest, next(iter(contract["parameter_types"].values()))) == shape == signature(dest, result):
                    choices.append((receiver + "." + expected, dest["path"], target))
            if not choices and fn["instance"] and not fn.get("by_reference"):
                row.setdefault("assembly_sites", []).append({
                    **site, "path":row["path"], "function":fn["name"], "language":language,
                    "namespace":info["namespace"], "producer":".".join(filter(None, producer or ())) or output,
                    "replace_line":"return " + site["application"] + ";", "await":fn["async"]})
            if len(choices) == 1:
                submit, contract_path, contract_name = choices[0]
                row["workflow_sites"].append({**site, "path":row["path"],"function":fn["name"],
                    "replace_line":"return " + site["application"] + ";", "submit":submit,
                    "await":fn["async"], "contract":contract_name, "contract_file":contract_path,
                    "basis":"Parsed local interface, receiver, return type and data projection"})


def calculation_inputs(body, args):
    """Trace parameter member reads through single-write locals. This never widens editable sites."""
    declarations, writes = defaultdict(list), Counter()
    nodes = list(descendants(body))
    for n in nodes:
        if n.type == "variable_declarator":
            writes[name(n)] += 1
            if len(children(n)) >= 2 and n.parent.parent.parent == body:
                declarations[name(n)].append(field(n,"value") or children(n)[-1])
            elif len(children(n)) >= 2 and n.parent.parent == body:
                declarations[name(n)].append(field(n,"value") or children(n)[-1])
        elif n.type == "assignment_expression":
            writes[text(field(n,"left"))] += 1
        elif n.type in ("update_expression","postfix_unary_expression","prefix_unary_expression"):
            for v in children(n):
                if v.type=="identifier":
                    writes[text(v)] += 1

    access = {"member_access_expression","field_access"}
    for n in nodes:
        if n.type != "assignment_expression":
            continue
        left, right = field(n,"left"), field(n,"right")
        if not left or left.type not in access or not right or writes[text(left)]!=1:
            continue
        if text(field(n,"operator")) not in ("","="):
            continue
        dest = name(left) or text(field(left,"field"))
        holder = field(left,"object") or field(left,"expression")
        if not dest.isidentifier():
            continue
        reads, steps, seen = {}, set(), set()
        pending = [right]
        while pending:
            part = pending.pop()
            if part.id in seen:
                continue
            seen.add(part.id)
            if part.type in ("lambda_expression","local_function_statement","class_declaration"):
                continue
            if part.type in access:
                receiver = text(field(part,"object") or field(part,"expression"))
                member = name(part) or text(field(part,"field"))
                if receiver in args and member.isidentifier() and part.parent.type!="invocation_expression":
                    reads[receiver,member] = part.start_point.row+1
            elif part.type=="identifier":
                token = text(part)
                if part.parent.type in access and (field(part.parent,"name")==part or field(part.parent,"field")==part):
                    continue
                if writes[token]==1 and declarations[token] and declarations[token][0].end_byte <= part.start_byte:
                    pending.append(declarations[token][0])
            elif part.type in ("method_invocation","invocation_expression"):
                method = receiver_call(part)[1]
                if method.isidentifier():
                    steps.add(method)
            elif part.type in ("conditional_expression","ternary_expression"):
                steps.add("conditional")
            elif part.type=="binary_expression":
                op = text(field(part,"operator"))
                if op:
                    steps.add(op)
            pending.extend(children(part))
        for (receiver,member),line in sorted(reads.items()):
            yield {"output":dest,"member":member,"receiver":receiver,"line":line,
                   "destination":text(holder) if holder and holder.type=="identifier" else "",
                   "assignment_line":n.start_point.row+1, "operations":sorted(steps),
                   "basis":"expression input" if steps else "assignment input"}
