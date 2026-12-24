"""Static SQL evidence for explicit equijoins. Never execute SQL or emit statement text."""
from collections import defaultdict
import re

IDENT = r"[A-Za-z_]\w*"
TABLE = rf"{IDENT}(?:\.{IDENT})?"
ALIAS = rf"(?:\s+(?:AS\s+)?((?!(?:LEFT|RIGHT|FULL|INNER|OUTER|JOIN|CROSS|ON|WHERE|ORDER|GROUP)\b){IDENT}))?"
JOIN = re.compile(rf"\bJOIN\s+({TABLE}){ALIAS}\s+ON\s+(.+?)(?=\s+(?:(?:LEFT|RIGHT|FULL|INNER|CROSS)(?:\s+OUTER)?\s+)?JOIN\b|\s+(?:WHERE|GROUP|ORDER|LIMIT|HAVING)\b|$)", re.I|re.S)
EQ = re.compile(rf"({IDENT})\.({IDENT})\s*=\s*({IDENT})\.({IDENT})", re.I)


def statements(text):
    text = re.sub(r"/\*.*?\*/|--[^\n]*|'(?:''|[^'])*'", " ", text, flags=re.S)
    result = []
    for sql in text.split(";"):
        if len(re.findall(r"\bSELECT\b",sql,re.I))!=1:
            continue
        first = re.search(rf"\bFROM\s+({TABLE}){ALIAS}",sql,re.I)
        if not first:
            continue
        def label(m):
            return (m[2] or m[1].split(".")[-1]).lower()
        aliases = {label(first):first[1].lower()}
        for match in JOIN.finditer(sql,first.end()):
            alias = label(match)
            if alias in aliases:
                break
            aliases[alias] = match[1].lower()
            pairs = defaultdict(list)
            condition = match[3].strip()
            if re.search(r"\bOR\b",condition,re.I):
                result.append([aliases[alias],"",[]])
                continue
            for part in re.split(r"\s+AND\s+",condition,re.I):
                eq = EQ.fullmatch(part.strip().lower())
                if not eq:
                    continue
                a,x,b,y=eq.groups()
                if b==alias:
                    a,x,b,y=b,y,a,x
                if a==alias and b!=a and b in aliases:
                    pairs[b].append([x,y])
            for other, columns in pairs.items():
                result.append([aliases[alias],aliases[other],columns])
            if not pairs:
                result.append([aliases[alias],"",[]])
    return result


def join_evidence(paths):
    tables = defaultdict(list)
    for path,symbols in paths.items():
        for table in symbols.get("tables",[]):
            tables[table["name"].lower()].append(table)
    foreign = defaultdict(list)
    rows = []
    for source, matches in sorted(tables.items()):
        if len(matches)!=1:
            continue
        for ref in matches[0]["foreign_keys"]:
            target = ref["table"].lower()
            keys = tuple(zip(ref["column"].lower().split(", "),ref["references"].lower().split(", ")))
            if len(tables.get(target,[]))!=1:
                continue
            if any(not {p[i] for p in keys} <= {f["name"].lower() for f in tables[t][0]["fields"]}
                   for i,t in enumerate((source,target))):
                continue
            foreign[source,target].append(set(keys))
            foreign[target,source].append({(y,x) for x,y in keys})
    for path,symbols in sorted(paths.items()):
        for left,right,pairs in symbols.get("joins",[]):
            found={tuple(p) for p in pairs}
            options = foreign[left,right]
            exact = [keys for keys in options if keys<=found]
            partial = [keys for keys in options if keys & found]
            if len(exact)==1:
                status = "Declared key covered"
            elif len(exact)>1 or len(partial)>1:
                status = "Ambiguous keys"
            elif partial:
                status = "Incomplete composite key"
            else:
                status = "Unverified join"
            def describe(keys):
                return ", ".join(f"{left}.{x} = {right}.{y}" for x,y in sorted(keys))
            rows.append([path,left,right,describe(found),status,describe(partial[0]-found) if len(partial)==1 else ""])
    return rows
