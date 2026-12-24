"""Static declaration evidence. Never evaluate a converter, SQL expression or fluent configuration."""
import ast
import re
from .frameworks import attributes, dotted, literal


def python_details(tree):
    imports, decorators, result = {}, set(), []
    for n in tree.body:
        if isinstance(n,ast.ImportFrom) and n.module and not n.level:
            for alias in n.names:
                imports[alias.asname or alias.name]=n.module+"."+alias.name
        if isinstance(n,ast.Import):
            for a in n.names:
                imports[a.asname or a.name.split(".")[0]]=a.name if a.asname else a.name.split(".")[0]
    def resolved(n):
        first,sep,rest=dotted(n).partition(".")
        return imports.get(first,"")+sep+rest
    classes=[n for n in tree.body if isinstance(n,ast.ClassDef)]
    for cls in classes:
        if any(resolved(b) in {"sqlalchemy.TypeDecorator","sqlalchemy.types.TypeDecorator"} for b in cls.bases):
            decorators.add(cls.name)
    for cls in classes:
        for n in cls.body:
            if not isinstance(n,(ast.Assign,ast.AnnAssign)):
                continue
            key=dotted(n.target if isinstance(n,ast.AnnAssign) else n.targets[0])
            value=n.value
            if key=="__table_args__" and isinstance(value,ast.Tuple):
                for call in value.elts:
                    if not isinstance(call,ast.Call) or resolved(call.func)!="sqlalchemy.ForeignKeyConstraint":
                        continue
                    if len(call.args)<2 or not all(isinstance(a,(ast.List,ast.Tuple)) for a in call.args[:2]):
                        continue
                    local=[literal(x) for x in call.args[0].elts]
                    remote=[x.value if isinstance(x,ast.Constant) and isinstance(x.value,str) else ""
                            for x in call.args[1].elts]
                    if (not local or not all(local) or len(set(local))!=len(local) or len(local)!=len(remote)
                            or len(set(remote))!=len(remote) or not all(re.fullmatch(r"\w+\.\w+",r) for r in remote)
                            or len({r.split(".")[0] for r in remote})!=1):
                        continue
                    result.append([call.lineno,cls.name,"SQLAlchemy key",", ".join(local),
                                   remote[0].split(".")[0],", ".join(x.split(".")[1] for x in remote),""])
            if isinstance(value,ast.Call) and resolved(value.func) in {"sqlalchemy.orm.mapped_column","sqlalchemy.Column"}:
                for arg in value.args:
                    token=dotted(arg.func if isinstance(arg,ast.Call) else arg)
                    if token in decorators:
                        col=literal(value.args[0]) or key
                        result.append([n.lineno,cls.name,"SQLAlchemy converter",key,"",col,token])
    return result


def fluent(node):
    from .managed_source import descendants, text
    rows=[]
    for stmt in descendants(node):
        if stmt.type!="expression_statement" or not stmt.named_children or stmt.named_children[0].type!="invocation_expression":
            continue
        code=re.sub(r"\s+","",text(stmt))
        m=re.fullmatch(r"\w+\.Entity<(\w+)>\(\)\.(.+);",code)
        if not m:
            continue
        owner, chain=m.groups()
        line=stmt.start_point.row+1
        table=re.fullmatch(r'ToTable\("(\w+)"\)',chain)
        if table:
            rows.append([line,owner,"EF table","",table[1],"",""])
            continue
        prop=re.fullmatch(r'Property\((\w+)=>\1\.(\w+)\)(?:\.HasColumnName\("(\w+)"\))?'
                          r'(?:\.HasConversion(?:<(\w+)>\(\)|\(new(\w+)\(\)\)))?',chain)
        if prop and any(prop.groups()[2:]):
            rows.append([line,owner,"EF property",prop[2],"",prop[3] or "",prop[4] or prop[5] or ""])
            continue
        link=re.fullmatch(r'HasOne\((\w+)=>\1\.(\w+)\)\.With(?:Many|One)\((?:\w+=>\w+\.\w+)?\)'
                          r'\.HasForeignKey\(([^()]+)\)(?:\.HasPrincipalKey\(([^()]+)\))?',chain)
        def members(expr):
            if not expr:
                return []
            var,_,body=expr.partition("=>")
            if not var.isidentifier():
                return []
            cols=body[4:-1].split(",") if body.startswith("new{") and body.endswith("}") else [body]
            if not all(re.fullmatch(re.escape(var)+r"\.\w+",c) for c in cols) or len(set(cols))!=len(cols):
                return []
            return [c.split(".")[1] for c in cols]
        if link:
            left,right=members(link[3]),members(link[4])
            if left and (not link[4] or len(left)==len(right)):
                rows.append([line,owner,"EF foreign key",", ".join(left),link[2],", ".join(right),""])
    return rows


def managed_details(root,language,modules):
    from .managed_source import descendants, name, kind
    if language=="csharp":
        return fluent(root) if "Microsoft.EntityFrameworkCore" in modules else []
    rows=[]
    for node in descendants(root):
        if node.type!="field_declaration":
            continue
        cls=node.parent.parent
        keys=[name(n) for n in descendants(node) if n.type=="variable_declarator"]
        if not cls or len(keys)!=1 or not name(cls):
            continue
        for attr,value in attributes(node):
            if not any(attr.startswith(pkg+".") or (pkg+"."+attr in modules or pkg+".*" in modules)
                       for pkg in ("javax.persistence","jakarta.persistence")):
                continue
            label=attr.split(".")[-1]
            if label=="Convert":
                conv=re.search(r"\bconverter\s*=\s*([\w.]+)\.class",value)
                if conv and not re.search(r"disableConversion\s*=\s*true",value):
                    rows.append([node.start_point.row+1,name(cls),"JPA converter",keys[0],"","",conv[1]])
            elif label=="JoinColumns":
                pairs=[]
                for part in re.findall(r'@(?:[\w.]+\.)?JoinColumn\(([^()]*)\)',value):
                    cols=dict(re.findall(r'\b(name|referencedColumnName)\s*=\s*"(\w+)"',part))
                    if len(cols)!=2:
                        pairs=[]
                        break
                    pairs.append((cols["name"],cols["referencedColumnName"]))
                if pairs and all(len(set(c))==len(pairs) for c in zip(*pairs)):
                    rows.append([node.start_point.row+1,name(cls),"JPA join columns",", ".join(a for a,b in pairs),
                                 kind(node),", ".join(b for a,b in pairs),""])
    return rows


def apply_fluent(records):
    """Enrich only unique managed declarations. Conflicting mappings lose column authority."""
    from collections import defaultdict
    classes=defaultdict(list)
    settings=defaultdict(set)
    for record in records:
        if record.get("language")!="csharp":
            continue
        info=record.get("symbols",{})
        for m in info.get("models",[]):
            classes[m["name"]].append(m)
        for line,owner,kind,attr,target,column,converter in info.get("orm_details",[]):
            if kind=="EF table":
                settings[owner,""].add((target,record["path"],line))
            elif kind=="EF property" and column:
                settings[owner,attr].add((column,record["path"],line))
    for (owner,attr),values in settings.items():
        if len(classes[owner])!=1:
            continue
        model=classes[owner][0]
        if not attr:
            names={v[0] for v in values}|({model["table"]} if model.get("table") else set())
            model["table"]=next(iter(names)) if len(names)==1 else ""
        elif sum(f["name"]==attr for f in model["fields"])==1:
            for col,file,line in sorted(values):
                if not any(c["member"]==attr and c["column"]==col for c in model["columns"]):
                    model["columns"].append({"member":attr,"column":col,"line":line,"configuration":file})


def reconcile(details,files):
    """Corroborate literal composite SQLAlchemy foreign keys with unambiguous DDL."""
    from collections import defaultdict
    tables=defaultdict(list)
    for file,record in files.items():
        for t in record.get("symbols",{}).get("tables",[]):
            tables[t["name"]].append(t)
    output=[]
    for file,line,name,kind,keys,target,cols,converter in details:
        if kind!="SQLAlchemy key":
            continue
        parents=[m["table"] for m in files[file]["symbols"]["models"] if m["name"]==name]
        source=parents[0] if len(parents)==1 else ""
        state="Schema unresolved"
        if len(tables[source])==len(tables[target])==1:
            actual=set(zip(keys.split(", "),cols.split(", "),strict=True))
            expected=[set(zip(f["column"].split(", "),f["references"].split(", "),strict=True))
                      for f in tables[source][0]["foreign_keys"] if f["table"]==target]
            defined=all({item[i] for item in actual}<={c["name"] for c in tables[t][0]["fields"]}
                        for i,t in enumerate((source,target)))
            state="Declared key covered" if defined and expected.count(actual)==1 else "Check column pairs"
        output.append([file,line,source,keys,target,cols,state])
    return output
