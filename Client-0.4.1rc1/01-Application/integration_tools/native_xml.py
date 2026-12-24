"""Compile ordered XML actions from the verified template, never from a sample."""
from importlib.resources import files
from string import Template

from lxml.etree import QName

from .applicants import INCOME_ARC
from .common import LPAError
from .mapping import SERIALIZE_NSMAP
from .requirements import ARC
from .requirements_policy import RELATIONSHIP_LIMIT
from .xml_tools import qname


def xml_library(profile, language, quote):
    graph = profile["application_graph"]
    prefixes = {namespace:prefix or "" for prefix,namespace in SERIALIZE_NSMAP.items()}

    def xml_name(tag, attr=False):
        name = QName(qname(tag,attr))
        return ", ".join(map(quote,(name.namespace or "",prefixes.get(name.namespace,""),name.localname)))

    def pointer(spec):
        if not spec:
            return ""
        mapping = profile["mappings"][spec["mapping"]] if "mapping" in spec else spec
        if "source" not in mapping or "constant" in mapping or "override_source" in mapping:
            raise LPAError("Unsupported native XML source")
        return mapping["source"]

    steps = []
    def emit(node,parent):
        ident = "n"+str(len(steps))
        args = [parent, xml_name(node["tag"]), quote(node.get("repeat","")),quote(pointer(node.get("text"))),
                str(bool(node.get("omit_empty"))).lower()]
        steps.append("var "+ident+" = child("+", ".join(args)+");")
        for attr, spec in node.get("attributes",{}).items():
            steps.append(f"attribute({ident}, {xml_name(attr,True)}, {quote(pointer(spec))});")
        for sub in node.get("children",[]):
            emit(sub,ident)

    emit(profile["template"],"root")
    groups = []
    if "organizations" in graph:
        path = quote(graph["organizations"])
        # The parties repeat independently of borrower labels and ownership links.
        if language == "java":
            groups.append(f"counts.put({path},list(get(data,{path})).size()); check(counts.get({path})>0);")
        else:
            groups.append(f"counts.Add({path},Get(data,{path}).GetArrayLength()); Check(counts[{path}]>0);")
    for group in graph["ownership"]:
        kind = group["type"]
        reverse = kind=="SERVICE"
        arc = "ROLE_IsAssociatedWith_SERVICE" if reverse else kind+"_IsAssociatedWith_ROLE"
        args = [quote(group["source"]),quote(group["owners"]),quote(kind),quote(ARC+arc),str(reverse).lower()]
        groups.append("group("+", ".join(args)+");")
    template = Template(files("integration_tools").joinpath("templates",f"xml-{language}.txt").read_text(encoding="utf8"))
    ns = [f"namespacePair({quote(prefix)},{quote(uri)});" for uri,prefix in prefixes.items()]
    return template.substitute(**{k:quote(v) for k,v in graph.items() if k!="ownership"},
        max_links=RELATIONSHIP_LIMIT,income_arc=quote(ARC+INCOME_ARC), envelope=xml_name("request:LPALoanAssessmentServiceRequest"),
        steps="\n        ".join(steps), groups="\n        ".join(groups), namespaces="\n        ".join(ns))
