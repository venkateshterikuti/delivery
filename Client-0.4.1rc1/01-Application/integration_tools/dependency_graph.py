"""File dependencies from indexed declarations, calls, ORM models and validated service maps."""
from collections import defaultdict, deque
from pathlib import PurePosixPath
import posixpath

from .common import digest


def distances(edges, start):
    result = {start:0} if start else {}
    queue = deque(result)
    while queue:
        path = queue.popleft()
        for other in edges[path]:
            if other not in result:
                result[other] = result[path]+1
                queue.append(other)
    return dict(sorted(result.items()))


def graph(report, site=None, services=None):
    from .repository import source_record
    files = {r["path"]:r for r in report["files"] if source_record(r)}
    models, tables, unique = defaultdict(list), defaultdict(list), defaultdict(list)
    for path,row in files.items():
        info = row.get("symbols",{})
        for m in info.get("models",[]):
            models[row["language"],m["name"]].append((path,info.get("namespace","")))
            if m.get("table"):
                tables[row["language"],m["table"]].append((path,m))
        for table in info.get("tables",[]):
            unique[table["name"]].append(path)
    projects = defaultdict(list)
    for path in files:
        if path.endswith(".csproj"):
            projects[PurePosixPath(path).parent].append(path)
    edges, orm, unresolved = set(), [], []
    for path,row in files.items():
        info = row.get("symbols",{})
        language = row.get("language")
        imports = info.get("imports",[])
        for dest, member in info.get("type_links",[]):
            edges.add((path,dest,"Declared type",member))
        if path.endswith(".cs"):
            owners = next((projects[p] for p in PurePosixPath(path).parents if p in projects),[])
            if len(owners)==1:
                edges.add((path,owners[0],"Nearest project","Verify build inclusion"))
        for item in imports:
            if item.get("resolved") in files:
                edges.add((path,item["resolved"],"Import",item["module"]))
            else:
                unresolved.append([path,item["module"]])
        for ref in info.get("projects",[]):
            if ref in files:
                edges.add((path,ref,"Project reference",""))
            else:
                unresolved.append([path,ref])
        for fn in info.get("functions",[]):
            for call in fn["local_calls"]:
                edges.add((path,call["path"],"Call",fn["name"]+" → "+call["function"]))
        for table in info.get("tables",[]):
            for fk in table["foreign_keys"]:
                found = unique[fk["table"]]
                if len(found)==1:
                    edges.add((path,found[0],"SQL foreign key",table["name"]+" → "+fk["table"]))
        for m in info.get("models",[]):
            for line,field,kind,token,detail in m.get("relationships",[]):
                ns, _, target = token.rpartition(".")
                if kind == "SQLAlchemy ForeignKey":
                    hits = [p for p,_ in tables[language,token]]
                elif language=="python":
                    aliases = [i for i in imports if i["alias"]==target]
                    if aliases:
                        hits = [p for i in aliases for p,_ in models[language,i["name"]] if p==i.get("resolved")]
                    else:
                        hits = [p for p,_ in models[language,target] if not ns]
                else:
                    spaces = {info.get("namespace","")}
                    for i in imports:
                        module = i["module"]
                        if language=="csharp":
                            spaces.add(module)
                        elif module.split(".")[-1] in (target,"*"):
                            spaces.add(module.rpartition(".")[0])
                    hits = [p for p,space in models[language,target] if space in ({ns} if ns else spaces)]
                status = "Ambiguous" if len(hits)>1 else "Unresolved"
                if len(hits)==1:
                    status = hits[0]
                    edges.add((path,status,kind,m["name"]+"."+field+" → "+token))
                orm.append([path,line,m["name"],field,kind,token,detail,status])
    for row in (services or {}).get("rows",[]):
        edges.add((row[2],row[6],"Declared service",row[3]+"."+row[5]+" → "+row[7]+"."+row[8]))
    forward, reverse = defaultdict(set), defaultdict(set)
    for src,dest,*_ in edges:
        forward[src].add(dest)
        reverse[dest].add(src)
    root = site["path"] if site else None
    details=sorted([p,*r] for p,f in files.items() for r in f.get("symbols",{}).get("orm_details",[]))
    from .orm_details import reconcile
    body = {"orm_keys":reconcile(details,files),"orm_details":details,"nodes":sorted(files), "edges":[list(e) for e in sorted(edges)],
            "unresolved_imports":sorted(unresolved), "relationships":sorted(orm),
            "workflow_dependencies":distances(forward,root), "workflow_dependents":distances(reverse,root),
            "partial":bool(report["truncated"] or report["unreadable_sources"])}
    return {**body, "graph_id":digest(body)}


def project_links(path, content):
    """Only literal local ProjectReference entries. No evaluation of MSBuild or DTDs."""
    from lxml import etree
    tree = etree.fromstring(content,parser=etree.XMLParser(resolve_entities=False,load_dtd=False,no_network=True))
    refs = []
    for node in tree.iter("{*}ProjectReference"):
        value = node.get("Include","").replace("\\","/")
        target = posixpath.normpath(posixpath.join(posixpath.dirname(path),value))
        if (value.endswith(".csproj") and not any(c in value for c in "$*?%:")
                and not PurePosixPath(target).is_absolute() and ".." not in PurePosixPath(target).parts):
            refs.append(target)
    return sorted(set(refs))
