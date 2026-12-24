"""Recognize value-preserving observations in paired columns without recording any sample values."""
from decimal import Decimal, InvalidOperation
from fractions import Fraction
import re

from .assistance import tokens
from .lineage import columns


def numbers(col):
    result = {}
    for idx,(kind,value) in col.items():
        if kind not in ("str","int","float") or not re.fullmatch(r"-?[0-9]{1,24}(?:\.[0-9]{1,12})?",str(value)):
            return None
        try:
            result[idx] = Fraction(Decimal(str(value)))
        except InvalidOperation:
            return None
    return result


def observations(raw, data, origins):
    src, dst = columns(raw), columns(data)
    findings = {}
    for path, paths in origins.items():
        if len(paths) not in (1,2) or len(set(paths)) != len(paths):
            continue
        output = numbers(dst[path])
        inputs = [numbers(src[p]) for p in paths]
        if not output or len(set(output.values())) < 3 or any(not v or v.keys()!=output.keys() for v in inputs):
            continue
        # Positional data supports review hints only. Never infer join order or a deployable rule.
        if len(inputs)==1:
            source = inputs[0]
            ratios = {output[i]/v for i,v in source.items() if v}
            if len(ratios)!=1:
                continue
            ratio = next(iter(ratios))
            if ratio<=0 or ratio==1 or any(source[i]*ratio!=output[i] for i in source):
                continue
            words = tokens(path.split("/")[-1]) | tokens(paths[0].split("/")[-1])
            if {"annual","monthly"} <= words or {"yearly","monthly"} <= words:
                label = "period conversion"
            elif words & {"cents","minor","currency","fx"}:
                label = "currency or minor-unit conversion"
            else:
                label = "proportional change"
            findings[path] = label + " observed. Verify rate, direction and units"
        else:
            a,b=inputs
            if min(len(set(v.values())) for v in inputs)<2:
                continue
            checks = {"sum":lambda i:a[i]+b[i], "difference":lambda i:a[i]-b[i],
                      "product":lambda i:a[i]*b[i], "quotient":lambda i:a[i]/b[i] if b[i] else None}
            matches = [k for k,fn in checks.items() if all(fn(i)==output[i] for i in output)]
            if len(matches)==1:
                findings[path] = "Observed "+matches[0]+". Verify formula and input order"
    return findings
