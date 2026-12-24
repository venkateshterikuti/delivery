"""Small, closed transformation vocabulary. No expression strings or inferred rates."""
from datetime import datetime
from fractions import Fraction
import re

from .common import LPAError

DATES = {"yyyymmdd": "%Y%m%d", "mm/dd/yyyy": "%m/%d/%Y", "dd/mm/yyyy": "%d/%m/%Y",
         "yyyy/mm/dd": "%Y/%m/%d", "dd-mm-yyyy": "%d-%m-%Y"}
CUSTOM = {"amount_ratio", "date_iso"}


def arguments(rule):
    """Canonical parameters shared by the preview and both native targets."""
    name = rule.get("transform","identity")
    if name not in tuple(CUSTOM):
        if set(rule) & {"ratio","add_when","layout","basis"}:
            raise LPAError("Unexpected transformation arguments")
        return []
    if not isinstance(rule.get("basis"),str) or not rule["basis"].strip():
        raise LPAError("Explain the client source format or conversion policy in basis")
    if name == "date_iso":
        if set(rule) & {"ratio","add_when","enum_map"} or rule.get("layout") not in tuple(DATES):
            raise LPAError("Supply an explicit supported calendar layout")
        return [rule["layout"]]
    pair = rule.get("ratio")
    if ("layout" in rule or "enum_map" in rule or not isinstance(pair,list) or len(pair)!=2
            or not all(type(i) is int and 0<i<=10**9 for i in pair)):
        raise LPAError("Use an explicit positive integer numerator and denominator")
    extra = rule.get("add_when",[])
    if "add_when" in rule and (not isinstance(extra,list) or len(extra)!=2 or
            not all(isinstance(k,str) and k.isidentifier() and not k.startswith("__") for k in extra)
            or extra[0]==extra[1]):
        raise LPAError("Conditional addition needs two distinct sibling field names")
    return [*map(str,pair),*extra]


def amount(value):
    if type(value) not in (str,int) or not re.fullmatch(r"-?[0-9]{1,15}(?:\.[0-9]{1,6})?",str(value)):
        raise LPAError("Use exact decimal strings or integers for conversion")
    return Fraction(str(value))


def convert(value,rule,siblings=None):
    if rule.get("transform") not in tuple(CUSTOM):
        raise LPAError("Unknown conversion")
    args = arguments(rule)
    if rule["transform"]=="date_iso":
        layout = args[0]
        if isinstance(value,str) and re.fullmatch(r"[0-9/-]+",value) and len(value)==len(layout):
            try:
                return datetime.strptime(value,DATES[layout]).date().isoformat()
            except ValueError:
                pass
        raise LPAError("Invalid source calendar date")
    total = amount(value)
    if len(args)==4:
        flag, bonus = args[2:]
        if not isinstance(siblings,dict) or type(siblings.get(flag)) is not bool or bonus not in siblings:
            raise LPAError("Missing or invalid conditional input in current record")
        supplement = amount(siblings[bonus])
        if siblings[flag]:
            total += supplement
    minor = total * int(args[0]) * 100 / int(args[1])
    if minor.denominator != 1:
        raise LPAError("Conversion requires an explicit upstream rounding decision")
    units, cents = divmod(abs(minor.numerator),100)
    return ("-" if minor<0 else "")+f"{units}.{cents:02d}"


def inputs(transforms):
    for path, rule in transforms.items():
        for member in rule.get("add_when",[]):
            yield path.rsplit("/",1)[0]+"/"+member


def display(transforms):
    rows = []
    for path,rule in sorted(transforms.items()):
        name = rule.get("transform","identity")
        if name in CUSTOM:
            args = arguments(rule)
            operation = ("Parse "+args[0]+" as ISO date" if name=="date_iso" else
                         (f"Add {args[3]} if {args[2]} is true, then " if len(args)==4 else "")+
                         f"multiply by {args[0]} / {args[1]} exactly to cents")
            rows.append([path,name,operation,rule["basis"],rule.get("on_missing","error")])
    return rows
