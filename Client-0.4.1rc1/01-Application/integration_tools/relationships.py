"""Static ORM declarations. No evaluation, implicit key selection or relationship traversal."""
import ast
import re
from .frameworks import attributes, dotted, literal


def python_links(cls, tree):
    imports = {}
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module and not node.level:
            for alias in node.names:
                imports[alias.asname or alias.name] = node.module+"."+alias.name
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports[alias.asname or alias.name.split(".")[0]] = alias.name if alias.asname else alias.name.split(".")[0]

    def resolve(fn):
        head, dot, tail = dotted(fn).partition(".")
        return imports.get(head,"")+dot+tail

    links = []
    for n in cls.body:
        if not isinstance(n,(ast.Assign,ast.AnnAssign)) or not isinstance(n.value,ast.Call):
            continue
        key = dotted(n.target if isinstance(n,ast.AnnAssign) else n.targets[0])
        if not key.isidentifier():
            continue
        call = n.value
        fn = resolve(call.func)
        if fn == "sqlalchemy.orm.relationship":
            target = ""
            if call.args:
                target = literal(call.args[0]) or dotted(call.args[0])
            elif isinstance(n,ast.AnnAssign):
                ann = n.annotation
                while isinstance(ann,ast.Subscript):
                    ann = ann.slice
                target = literal(ann) or dotted(ann)
            inverse = next((literal(k.value) for k in call.keywords if k.arg=="back_populates"),"")
            links.append([n.lineno,key,"SQLAlchemy relationship",target,inverse])
        if fn in {"sqlalchemy.Column","sqlalchemy.orm.mapped_column"}:
            for arg in call.args:
                if (isinstance(arg,ast.Call) and resolve(arg.func)=="sqlalchemy.ForeignKey" and arg.args
                        and isinstance(arg.args[0],ast.Constant) and isinstance(arg.args[0].value,str)):
                    table, _, column = arg.args[0].value.rpartition(".")
                    if table.isidentifier() and column.isidentifier():
                        links.append([n.lineno,key,"SQLAlchemy ForeignKey",table,column])
    return links


def managed_links(body, fields, language, modules):
    from .managed_source import descendants, name
    links = []
    types = {f["name"]:f["type"] for f in fields}
    java = language == "java"
    packages = ("javax.persistence","jakarta.persistence") if java else ("System.ComponentModel.DataAnnotations.Schema",)

    def target(member):
        typ = types.get(member,"").rstrip("?")
        generic = re.fullmatch(r"(?:[\w.]+)<([\w.]+)>", typ)
        return generic[1] if generic else typ if re.fullmatch(r"[\w.]+",typ) else ""

    for n in body:
        if n.type not in ("field_declaration","property_declaration"):
            continue
        names = [name(n)] if n.type=="property_declaration" else [
            name(v) for v in descendants(n) if v.type=="variable_declarator"]
        if len(names)!=1:
            continue
        key = names[0]
        known = {}
        for attr, value in attributes(n):
            a = attr.split(".")[-1].removesuffix("Attribute")
            if any(attr.startswith(pkg+".") or ("." not in attr and
                    (pkg in modules if not java else bool({pkg+"."+a,pkg+".*"} & modules))) for pkg in packages):
                known[a] = value
        for relation, value in known.items():
            member, detail = key, ""
            if java:
                if relation not in ("ManyToOne","OneToOne","OneToMany","ManyToMany"):
                    continue
                arg = re.search(r'\bmappedBy\s*=\s*"(\w+)"',value)
                join = re.search(r'\bname\s*=\s*"(\w+)"',known.get("JoinColumn",""))
                detail = arg[1] if arg else join[1] if join else ""
            else:
                if relation not in ("ForeignKey","InverseProperty"):
                    continue
                arg = re.fullmatch(r'[\w.]+\(\s*(?:"(\w+)"|nameof\(\s*(\w+)\s*\))\s*\)',value)
                if arg:
                    detail = arg[1] or arg[2]
                    if relation=="ForeignKey" and detail in types and target(key) in {
                            "string","int","long","short","Guid","uint","byte"}:
                        member, detail = detail, key
            links.append([n.start_point.row+1,member,("JPA " if java else "EF ")+relation,target(member),detail])
    return links
