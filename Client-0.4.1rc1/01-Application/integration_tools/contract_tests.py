"""Generate trial checks from approved pointers. Never run an untrusted client command."""
from copy import deepcopy
import hashlib
import re

from .applicants import MAX_BORROWERS, bind_graph
from .common import LPAError, digest
from .mapping import MISSING, resolve


def native_check(language, expected):
    # Only a verified hexadecimal digest is interpolated. Never embed repository identifiers.
    if not re.fullmatch("[a-f0-9]{64}",expected):
        raise LPAError("Invalid reviewed sample fingerprint")
    sources={
        "python":("capture_check.py",'''import hashlib, pathlib, sys
if len(sys.argv)!=3 or any(hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()!="HASH" for p in sys.argv[1:]):
    raise SystemExit("Capture differs from reviewed samples")
'''),
        "java":("CaptureCheck.java",'''import java.nio.file.*;
import java.security.MessageDigest;
import java.util.HexFormat;
public class CaptureCheck {
    public static void main(String[] args) throws Exception {
        if (args.length!=2) throw new IllegalArgumentException();
        for (String path : args) {
            byte[] hash=MessageDigest.getInstance("SHA-256").digest(Files.readAllBytes(Path.of(path)));
            if (!HexFormat.of().formatHex(hash).equals("HASH")) throw new AssertionError("Capture differs from review");
        }
    }
}
'''),
        "csharp":("CaptureCheck.cs",'''using System;
using System.IO;
using System.Security.Cryptography;
if (args.Length!=2) throw new ArgumentException();
foreach (var path in args)
    if (!Convert.ToHexString(SHA256.HashData(File.ReadAllBytes(path))).Equals("HASH",StringComparison.OrdinalIgnoreCase))
        throw new InvalidDataException("Capture differs from review");
''')}
    for lang,ext in (("typescript","mts"),("javascript","mjs")):
        sources[lang]=("capture_check."+ext,'''import { readFileSync } from "node:fs";
import { createHash } from "node:crypto";
if (process.argv.length !== 4 || process.argv.slice(2).some(path =>
    createHash("sha256").update(readFileSync(path)).digest("hex") !== "HASH"))
    throw new Error("Capture differs from review");
''')
    if language not in sources:
        return None
    name,text=sources[language]
    return name,text.replace("HASH",expected).encode()


def generate(profile):
    evidence=profile["onboarding"]
    if not evidence.get("sample_set_id"):
        return {}
    names=["captures-match","local-xml"]
    graph=profile.get("application_graph")
    if graph:
        names.extend(["empty-borrowers","excess-borrowers","duplicate-borrower"])
        for i,group in enumerate(graph["ownership"]):
            path=group["source"]+"/*"+group["owners"][1:]+"/*"
            if path in evidence["shape"]:
                names.append("duplicate-owner-"+str(i))
        jobs=graph["borrowers"]+"/*"+graph["employers"][1:]+"/*"
        if jobs in evidence["shape"]:
            names.append("duplicate-employer")
        payments=graph["borrowers"]+"/*"+graph["incomes"][1:]+"/*"
        if payments in evidence["shape"]:
            names.append("income-indicator")
    check=native_check(evidence["repository"]["language"],evidence["sample_set_id"])
    result={"tests":["contract/"+n for n in names],"samples":evidence.get("sample_count",1),
            "sample_id":evidence["sample_set_id"],"graph":graph}
    if check:
        result.update(file=check[0],sha256=hashlib.sha256(check[1]).hexdigest())
        result["tests"].append("contract/native-captures")
    return result


def rejects(name,samples,graph):
    for original in samples:
        data=deepcopy(original)
        people=resolve(graph["borrowers"],data,data)
        if name=="empty-borrowers":
            people.clear()
            message="Expected between"
        elif name=="excess-borrowers":
            people.extend(deepcopy(people[0]) for _ in range(MAX_BORROWERS+1-len(people)))
            message="Expected between"
        elif name=="duplicate-borrower":
            people[:]=[deepcopy(people[0]),deepcopy(people[0])]
            message="Duplicate borrower"
        elif name=="duplicate-employer":
            jobs=next((a for p in people if (a:=resolve(graph["employers"],data,p))),None)
            if not jobs:
                continue
            jobs.append(deepcopy(jobs[0]))
            message="Duplicate employer"
        elif name=="income-indicator":
            incomes=next((r for p in people for r in resolve(graph["incomes"],data,p)),None)
            if incomes is None:
                continue
            parts=graph["employment_indicator"].rsplit("/",1)
            parent=resolve(parts[0],data,incomes)
            field=parts[1].replace("~1","/").replace("~0","~")
            if isinstance(parent,dict):
                del parent[field]
            elif isinstance(parent,list):
                parent[int(field)]=None
            else:
                raise LPAError("Cannot locate income indicator")
            message="boolean employment indicator"
        elif name.startswith("duplicate-owner-"):
            group=graph["ownership"][int(name.rsplit("-",1)[1])]
            items=resolve(group["source"],data,data)
            if not items:
                continue
            owners=resolve(group["owners"],data,items[0])
            owners.append(owners[0])
            message="duplicate applicant owner"
        else:
            raise LPAError("Unknown generated check")
        try:
            bind_graph(data,graph,resolve,MISSING)
        except LPAError as error:
            if message in str(error):
                return
            raise
        break
    raise LPAError("Generated negative check failed or lacked a usable sample")


def exercise(profile,toolkit,baseline,captures):
    spec=generate(profile)
    if not spec or len(captures)!=spec["samples"] or digest(baseline)!=spec["sample_id"] or digest(captures)!=spec["sample_id"]:
        raise LPAError("Trial outputs differ from the complete ordered set of approved samples")
    for sample in captures:
        xml,report=toolkit.build(sample,profile)
        if not xml or report["status"]!="local_checks_passed":
            raise LPAError("Trial XML validation failed")
    passed=[]
    for name in spec["tests"]:
        if name=="contract/native-captures":
            continue
        if name not in ("contract/captures-match","contract/local-xml"):
            rejects(name.split("/")[1],captures,spec["graph"])
        passed.append(name)
    return {"status":"passed","passed":passed,"samples":len(captures),
            "native_test":spec.get("file"),"client_execution_performed":False,"can_apply":False}
