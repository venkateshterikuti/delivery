"""Infer review-only conversion families over paired records. Never emit a sample value."""
from collections import Counter, defaultdict
from datetime import datetime
from itertools import permutations
import re

from .assistance import tokens
from .calculations import numbers
from .mapping import resolve
from .common import LPAError


def _identities(graph):
    if not graph:
        return {}
    people=graph["borrowers"]
    return {people:graph["borrower_id"],
            people+"/*"+graph["employers"][1:]:graph["employer_id"],
            people+"/*"+graph["incomes"][1:]:graph["income_employer_id"]}


def aligned(data,graph):
    """Use composite identities across nested scopes. Omit unkeyed or duplicate arrays."""
    keys=_identities(graph)
    result=defaultdict(dict)
    unavailable=set()
    coordinates_by_scope=defaultdict(set)
    identifiers={path+"/*"+key[1:] for path,key in keys.items()}
    def visit(value,path,coordinates):
        if isinstance(value,dict):
            for key,child in value.items():
                visit(child,path+"/"+key.replace("~","~0").replace("/","~1"),coordinates)
        elif isinstance(value,list):
            if path not in keys:
                return
            ids=[resolve(keys[path],data,item) for item in value]
            if (any(type(i) not in (str,int) or not str(i).strip() for i in ids)
                    or len(set(map(str,ids)))!=len(ids)):
                unavailable.add(path+"/*/")
                return
            for key,child in zip(ids,value):
                identity=coordinates+((type(key).__name__,key),)
                coordinates_by_scope[path+"/*"].add(identity)
                visit(child,path+"/*",identity)
        else:
            result[path][coordinates]=(type(value).__name__,value)
    visit(data,"$",())
    def complete(path,column):
        if path in identifiers or any(path.startswith(prefix) for prefix in unavailable):
            return False
        if tokens(path.split("/")[-1]) & {"id","identifier","key"}:
            return False
        if "/*/" in path:
            return column.keys()==coordinates_by_scope[path.rsplit("/*/",1)[0]+"/*"]
        return True
    return {k:v for k,v in result.items() if complete(k,v)}


def date_change(a,b):
    if not all(x[0]==y[0]=="str" and re.fullmatch(r"\d{4}-\d\d-\d\d",y[1])
               for x,y in zip(a,b)):
        return None
    formats=[]
    for fmt in ("%Y%m%d","%m/%d/%Y","%d/%m/%Y","%Y/%m/%d","%d-%m-%Y"):
        try:
            if all(len(x[1])==(8 if fmt=="%Y%m%d" else 10) and
                   datetime.strptime(x[1],fmt).date().isoformat()==y[1] for x,y in zip(a,b)):
                formats.append(fmt)
        except ValueError:
            pass
    if formats:
        return "Date "+formats[0]+" to ISO" if len(formats)==1 else "Ambiguous date order"
    return None


def unary(src,dest):
    if src.keys()!=dest.keys() or src==dest or len(set(src.values()))<2:
        return None
    a,b=[src[i] for i in dest],list(dest.values())
    date=date_change(a,b)
    if date:
        return date
    x,y=numbers(src),numbers(dest)
    if x and y:
        ratios={y[i]/v for i,v in x.items() if v}
        if len(ratios)!=1 or any(y[i] for i,v in x.items() if not v):
            return None
        ratio=next(iter(ratios))
        if ratio==1:
            return "Numeric representation"
        if ratio>0 and len(set(x.values()))>=3:
            return "Proportional conversion"
        return None
    if (not all(t in ("str","int","bool") for t,_ in a+b)
            or any(t=="str" and re.search(r"\d[/-]\d",v) for t,v in a+b)):
        return None
    # Require repeat observations of every code, never retain a codebook.
    counts=Counter(a)
    if min(counts.values())<2 or len(set(b))!=len(counts) or len(set(zip(a,b)))!=len(counts):
        return None
    return "Consistent code translation"


def discover(sources,samples,graph):
    if not sources or len(sources)!=len(samples) or any(not isinstance(s,dict) for s in sources):
        raise LPAError("Supply one observation object per reviewed sample in the same order")
    def combine(items):
        result=defaultdict(dict)
        for index,item in enumerate(items):
            for path,col in aligned(item,graph).items():
                result[path].update({(index,*coords):v for coords,v in col.items()})
        return {p:c for p,c in result.items() if len({i[0] for i in c})==len(items)}
    raw,target=combine(sources),combine(samples)
    parents=defaultdict(list)
    for p in raw:
        parents[p.rsplit("/",1)[0]].append(p)
    rows=[]
    for path,y in sorted(target.items()):
        if raw.get(path)==y or len(set(y.values()))<2:
            continue
        siblings=sorted(p for p in parents[path.rsplit("/",1)[0]] if raw[p].keys()==y.keys())
        if path in siblings:
            siblings=[path]
        if len(siblings)>64:
            rows.append([path,"","Too many possible inputs",len(y),"Supply explicit origins"])
            continue
        candidates=[]
        for p in siblings:
            label=unary(raw[p],y)
            if label=="Consistent code translation":
                domain={"code","type","category","class","status","enum","indicator"}
                if not all(tokens(k.split("/")[-1]) & domain for k in (p,path)):
                    continue
            if label:
                if label=="Proportional conversion":
                    words=tokens(p.split("/")[-1])|tokens(path.split("/")[-1])
                    if words & {"minor","cents","currency","fx"}:
                        label="Currency or minor-unit conversion"
                    elif words & {"annual","yearly"} and "monthly" in words:
                        label="Period conversion"
                candidates.append((label,p))
        numeric=numbers(y)
        if numeric and len(set(numeric.values()))>=3 and len(siblings)<=16:
            nums={p:numbers(raw[p]) for p in siblings}
            for left,right in permutations(siblings,2):
                a,b=nums[left],nums[right]
                if not a or not b or min(len(set(a.values())),len(set(b.values())))<2:
                    continue
                for label,fn in (("Sum",lambda i:a[i]+b[i]),("Difference",lambda i:a[i]-b[i]),
                                 ("Product",lambda i:a[i]*b[i]),("Quotient",lambda i:a[i]/b[i] if b[i] else None)):
                    if label in ("Sum","Product") and left>right:
                        continue
                    if all(fn(i)==numeric[i] for i in numeric):
                        candidates.append((label,left+" , "+right))
        if len(candidates)==1:
            label,source=candidates[0]
            rows.append([path,source,label,len(y),"Verify direction, units and representation"])
        elif candidates:
            rows.append([path,"","Competing transformations",len(y),"Resolve upstream source and operation"])
    return rows



def calculations(evidence):
    """Report arithmetic found on resolved projections, even without paired data."""
    expressions = defaultdict(set)
    columns = defaultdict(set)
    for path,source,route,operations,*_ in evidence.get("draft_lineage",[]):
        if source and route:
            columns[path].add(source)
            expressions[path].update(part.strip() for part in re.split(r" → |, ",operations) if part.strip())
    arithmetic = {"Add","Sub","Mult","Div","FloorDiv","Mod","Pow","+","-","*","/","%"}
    return [[path,", ".join(sorted(columns[path])),", ".join(sorted(ops)),
             "Verify conditions, input units and rounding in the client code"]
            for path,ops in sorted(expressions.items()) if ops & arithmetic]
