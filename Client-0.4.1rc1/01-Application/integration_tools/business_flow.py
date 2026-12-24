"""Read-only branch, dispatch and SQL evidence. Never add inferred edges to editable sites."""
import ast
from collections import defaultdict
import re


def python_flow(fn):
    """Backward slice through local writes, retaining all branches and guards, never literals."""
    writes = defaultdict(list)
    outputs = []
    def collect(node, guards=()):
        if isinstance(node, (ast.Lambda,ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)):
            return
        if isinstance(node, ast.If):
            for child in node.body+node.orelse:
                collect(child,(*guards,node.test))
            return
        if isinstance(node,(ast.Assign,ast.AnnAssign,ast.AugAssign)) and node.value:
            targets = node.targets if isinstance(node,ast.Assign) else [node.target]
            for target in targets:
                if isinstance(target,ast.Name):
                    writes[target.id].append((node.value,guards))
                elif isinstance(target,ast.Subscript) and isinstance(target.slice,ast.Constant):
                    key=target.slice.value
                    if isinstance(key,str) and key.isidentifier():
                        outputs.append((key,node.value,guards))
        if isinstance(node,ast.Return) and node.value and not isinstance(node.value,ast.Dict):
            outputs.append(("return", node.value,guards))
        if isinstance(node,ast.Dict):
            for key,val in zip(node.keys,node.values):
                if isinstance(key,ast.Constant) and isinstance(key.value,str) and key.value.isidentifier():
                    outputs.append((key.value,val,guards))
        for child in ast.iter_child_nodes(node):
            collect(child,guards)
    for stmt in fn.body:
        collect(stmt)
    params = {a.arg for a in fn.args.args+fn.args.kwonlyargs+fn.args.posonlyargs}
    rows = []
    for dest,expr,guards in outputs:
        queue,seen,reads,ops = [expr,*guards],set(),set(),set()
        if guards:
            ops.add("branch")
        while queue:
            n=queue.pop()
            if id(n) in seen or isinstance(n,(ast.Lambda,ast.FunctionDef,ast.AsyncFunctionDef)):
                continue
            seen.add(id(n))
            if isinstance(n,ast.Name):
                if n.id in params:
                    reads.add(n.id)
                for value,conditions in writes[n.id]:
                    if value.lineno <= n.lineno:
                        queue.extend((value,*conditions))
                        if conditions:
                            ops.add("branch")
            if isinstance(n,ast.Attribute) and isinstance(n.value,ast.Name):
                reads.add(n.value.id+"."+n.attr)
            if isinstance(n,ast.Subscript) and isinstance(n.value,ast.Name) and isinstance(n.slice,ast.Constant):
                key=n.slice.value
                if isinstance(key,str) and key.isidentifier():
                    reads.add(n.value.id+"."+key)
            if isinstance(n,ast.IfExp):
                ops.add("conditional")
            if isinstance(n,ast.BoolOp):
                ops.add("fallback" if isinstance(n.op,ast.Or) else "guard")
            if isinstance(n,ast.BinOp):
                ops.add(type(n.op).__name__)
            if isinstance(n,ast.Call):
                func=getattr(n.func,"id",getattr(n.func,"attr",""))
                if func:
                    ops.add(func)
            queue.extend(ast.iter_child_nodes(n))
        if reads and ops:
            rows.append([expr.lineno,dest,", ".join(sorted(reads)),", ".join(sorted(ops))])
    return rows


def managed_flow(body):
    from .managed_source import children, descendants, field, text, name, receiver_call
    nodes=list(descendants(body))
    writes=defaultdict(list)
    outputs=[]
    for n in nodes:
        if n.type=="variable_declarator" and len(children(n))>=2:
            writes[name(n)].append(children(n)[-1])
            if any(v.type in ("conditional_expression","ternary_expression") or
                   (v.type=="binary_expression" and text(field(v,"operator"))=="??")
                   for v in descendants(n)):
                outputs.append((name(n),children(n)[-1]))
        if n.type=="assignment_expression":
            left,right=field(n,"left"),field(n,"right")
            if left and right:
                if left.type=="identifier":
                    writes[text(left)].append(right)
                elif left.type in ("field_access","member_access_expression"):
                    outputs.append((text(left).split(".")[-1],right))
        if n.type in ("return_statement","arrow_expression_clause") and children(n):
            outputs.append(("return",children(n)[0]))
    result=[]
    for dest,expr in outputs:
        pending,seen,reads,ops=[expr],set(),set(),set()
        while pending:
            node=pending.pop()
            if node.id in seen:
                continue
            seen.add(node.id)
            if node.type=="identifier":
                reads.add(text(node))
                pending.extend(v for v in writes[text(node)] if v.end_byte<=node.start_byte)
            if node.type in ("conditional_expression","ternary_expression"):
                ops.add("conditional")
            if node.type=="binary_expression":
                op=text(field(node,"operator"))
                if op:
                    ops.add("fallback" if op=="??" else op)
            if node.type in ("invocation_expression","method_invocation"):
                method=receiver_call(node)[1]
                if method.isidentifier():
                    ops.add(method)
            parent=node.parent
            if parent and parent.type in ("assignment_expression","return_statement"):
                while parent and parent!=body:
                    if parent.type=="if_statement":
                        ops.add("branch")
                        test=field(parent,"condition")
                        if test is not None:
                            pending.append(test)
                    parent=parent.parent
            pending.extend(children(node))
        if reads and ops and dest.isidentifier():
            result.append([expr.start_point.row+1,dest,", ".join(sorted(reads)),", ".join(sorted(ops))])
    return result


def sql_flow(text):
    """Single static SELECT projections with explicit aliases, without dynamic SQL."""
    clean=re.sub(r"/\*.*?\*/|--[^\n]*|'(?:''|[^'])*'",lambda m:" "+'\n'*m[0].count('\n'),text,flags=re.S)
    declarations=list(re.finditer(r"\bCREATE\s+(?:OR\s+(?:ALTER|REPLACE)\s+)?(VIEW|PROCEDURE|PROC)\s+([\w.]+)",clean,re.I))
    result=[]
    for index,match in enumerate(declarations):
        body=clean[match.end():declarations[index+1].start() if index+1<len(declarations) else None]
        if re.search(r"\b(?:EXEC(?:UTE)?|UNION|MERGE|JOIN|WITH)\b",body,re.I) or len(re.findall(r"\bSELECT\b",body,re.I))!=1:
            continue
        query=re.search(r"\bSELECT\s+([^;]+?)\s+FROM\s+([\w.]+)",body,re.I)
        if not query:
            continue
        depth,start=0,0
        for i,char in enumerate(query[1]+","):
            depth+=(char=="(")-(char==")")
            if char!="," or depth:
                continue
            col=query[1][start:i]
            start=i+1
            alias=re.fullmatch(r"(.+?)\s+AS\s+(\w+)\s*",col,re.I|re.S)
            if alias:
                ops=set(re.findall(r"\b(?:SUM|AVG|COUNT|MAX|MIN|COALESCE|CASE|NULLIF|ISNULL)\b",alias[1].upper()))
                names=re.findall(r"\b[A-Za-z_]\w*(?:\.\w+)?",alias[1])
                refs=sorted({n for n in names if n.upper() not in ops|set("WHEN THEN ELSE END IS NOT NULL AND OR AS TRUE FALSE".split())})
                result.append([clean.count("\n",0,match.start())+1,match[1].upper()+" "+match[2],
                               alias[2],query[2]+" · "+", ".join(refs),", ".join(sorted(ops))])
    return result


def report(paths, chain):
    rows=set()
    implementers=defaultdict(set)
    for path,info in paths.items():
        for line,owner,dest,inputs,ops in info.get("sql_flow",[]):
            rows.add((path,line,owner,dest,inputs,ops,"SQL declaration only"))
        for model in info.get("models",[]):
            for base in model.get("bases",[]):
                implementers[base].add((path,model["name"]))
    for fn in chain:
        for line,dest,inputs,ops in fn.get("flow",[]):
            rows.add((fn["path"],line,fn["name"],dest,inputs,ops,"Static flow"))
        scope={**fn.get("dependencies",{}),**fn.get("parameter_types",{})}
        for call in fn["calls"]:
            receiver,_,method=call.rpartition(".")
            contract=scope.get(receiver)
            if not contract:
                continue
            choices=[(file,impl) for file,owner in sorted(implementers[contract])
                     if file.rsplit(".",1)[-1]==fn["path"].rsplit(".",1)[-1]
                     for impl in paths[file].get("functions",[]) if impl["name"]==owner+"."+method]
            for file,impl in choices:
                status="Possible implementation" if len(choices)==1 else "Ambiguous dispatch"
                rows.add((file,impl["line"],impl["name"],call,contract,fn["path"]+" · "+fn["name"],status))
                if len(choices)==1:
                    for line,dest,inputs,ops in impl.get("flow",[]):
                        rows.add((file,line,impl["name"],dest,inputs,ops,"Verify runtime dispatch"))
    return [list(r) for r in sorted(rows)]
