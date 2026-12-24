"""Compile the supported native subset from the same pinned requirement contracts as Python."""
from importlib.resources import files
from string import Template
import re
from .common import LPAError
from .requirements_policy import SUBJECT_LIEN
from .requirements import compile_requirements


def native_policy(profile,catalog,language,quote):
    contracts=compile_requirements(catalog)
    selected={m["field_key"] for m in profile["mappings"].values()}
    lines=[]
    employer_segments=set()
    for spec in contracts["fields"]:
        key=spec["field_key"]
        if key not in selected:
            continue
        fmt=" ".join(spec["format"].split())
        size=0
        pattern=""
        if m:=re.fullmatch(r"String (\d+)",fmt):
            size=int(m[1])
        elif m:=re.fullmatch(r"Numeric (\d+)",fmt):
            pattern="[0-9]{1,"+m[1]+"}"
        elif m:=re.fullmatch(r"(?:Amount|Percent) (\d+)\.(\d+)",fmt):
            pattern="-?[0-9]{1,"+m[1]+"}(?:[.][0-9]{1,"+m[2]+"})?"
        elif fmt=="Boolean":
            pattern="true|false"
        enums=sorted(set(spec["enums"] or []))
        if spec["uid"]==SUBJECT_LIEN[0]:
            enums=[SUBJECT_LIEN[1]]
        if spec["term"] in {"EmploymentStatusType","PartyRoleType"}:
            for segment in spec["segments"]:
                match=re.search(":"+spec["term"]+"='([^']+)'",segment)
                if match:
                    enums=[match[1]]
                    if segment.startswith("mismo:EMPLOYER["):
                        employer_segments.add(segment)
        args=[quote(key),quote(pattern),str(size),str(fmt=="Date YYYY-MM-DD").lower(),
              str(spec["prohibited"] or spec["unused"]).lower(),"new String[]{"+",".join(map(quote,enums))+"}"]
        lines.append("contract("+", ".join(args)+");")
    limits={c["child"]:c["max"] for c in contracts["containers"] if "[" not in c["child"]}
    graph=profile["application_graph"]
    get=lambda path: ("get" if language=="java" else "Get")+"(data, "+quote(path)+")"
    checks=[]
    for group in graph["ownership"]:
        target="mismo:"+group["type"]
        if target in limits:
            checks.append(f'limit({get(group["source"])}, {limits[target]});')
    if len(employer_segments)==1:
        employer_limit=next((c["max"] for c in contracts["containers"] if c["child"] in employer_segments),None)
        if employer_limit is not None:
            jobs=quote(graph["employers"])
            people=get(graph["borrowers"])
            if language=="java":
                checks.append(f"for (Object party:list({people})) limit(get(party,{jobs}),{employer_limit});")
            else:
                checks.append(f"foreach (var party in {people}.EnumerateArray()) limit(Get(party,{jobs}),{employer_limit});")
    roles=profile["lifecycle_sources"]
    if not {"application_id","submission_id"}<=roles.keys():
        raise LPAError("Native state requires reviewed lifecycle fields")
    template=Template(files("integration_tools").joinpath("templates",f"policy-{language}.txt").read_text(encoding="utf8"))
    body=template.substitute(contracts="\n        ".join(lines),limits="\n        ".join(checks),
        incomes=quote(graph["incomes"]),people=get(graph["borrowers"]),max_income=limits["mismo:CURRENT_INCOME_ITEM"],
        application=get(roles["application_id"]),operation=get(roles["submission_id"]),
        approval=quote(profile["mapping_review"]["approval_id"]))
    return body,len(lines)
