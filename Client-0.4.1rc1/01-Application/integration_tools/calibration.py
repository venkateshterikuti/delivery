"""Fit an optional reliability curve on labeled, separate client exports. No raw values retained."""
from collections import defaultdict
from .common import LPAError, digest
from .assistance import suggest_mappings
from .binding_generation import binding_options
from .binding_evidence import SCORER_VERSION, schema_exceptions, scoped_suggestions
from .approval import internal_sources
from .requirements_policy import POLICY_VERSION


def fit(scores):
    """Pool adjacent violations, with a symmetric one-success, one-failure prior per score."""
    buckets = defaultdict(list)
    for score, correct in scores:
        buckets[score].append(int(correct))
    blocks = []
    for score, labels in sorted(buckets.items()):
        blocks.append([score,score,sum(labels)+1,len(labels)+2,len(labels)])
        while len(blocks)>1:
            a,b=blocks[-2:]
            if a[2]*b[3] <= b[2]*a[3]:
                break
            blocks[-2:]=[[a[0],b[1],a[2]+b[2],a[3]+b[3],a[4]+b[4]]]
    return [{"low":a,"high":b,"estimate":round(y/n,6),"observations":size} for a,b,y,n,size in blocks]


def estimate(blocks,score):
    return min(blocks,key=lambda b:max(b["low"]-score,score-b["high"],0))


def train(dataset,catalog,schema,client_id=None):
    exceptions = schema_exceptions(catalog,schema)
    known = {f["uid"] for f in catalog["fields"]}
    seen, names, scores, missing = set(),set(),{},{}
    if not isinstance(dataset,dict) or set(dataset)!={"train","holdout"}:
        raise LPAError("Supply separate train and holdout exports")
    for split in ("train","holdout"):
        scores[split],missing[split]=[],0
        for case in dataset[split]:
            name,sample,labels=case["group"],case["sample"],case["labels"]
            if not isinstance(name,str) or not name.strip() or name.strip().casefold() in names or digest(sample) in seen:
                raise LPAError("Use distinct client groups and samples")
            seen.add(digest(sample))
            names.add(name.strip().casefold())
            initial=suggest_mappings(sample,catalog)
            options=binding_options(sample,initial,case.get("options",{}))
            if not options.get("application_graph"):
                raise LPAError("Calibration requires a resolved application graph")
            report=scoped_suggestions(sample,catalog,initial,options,{},exceptions)
            special=internal_sources(options)
            rows={r["path"]:r for r in report["fields"] if r["path"] not in special}
            if set(labels)!=set(rows) or any(v is not None and v not in known for v in labels.values()):
                raise LPAError("Label every nonstructural field with a catalog UID or null")
            for path,row in rows.items():
                if not row["candidates"]:
                    missing[split]+=1
                    continue
                best=row["candidates"][0]
                scores[split].append((best["confidence_score"],best["uid"]==labels[path]))
        if not scores[split]:
            raise LPAError("Each split needs scored examples")
    blocks=fit(scores["train"])
    def brier(calibrated):
        return round(sum(((estimate(blocks,s)["estimate"] if calibrated else s/100)-y)**2
                         for s,y in scores["holdout"])/len(scores["holdout"]),6)
    result={"format":1,"scorer_version":SCORER_VERSION,"catalog_id":catalog["catalog_id"],"dataset_id":digest(dataset),"blocks":blocks,
            "scored":{k:len(v) for k,v in scores.items()},"no_candidate":missing,
            "holdout_raw_brier":brier(False),"holdout_calibrated_brier":brier(True)}
    if client_id:
        result.update(policy=POLICY_VERSION,client_scope=digest(client_id),sample_hashes=sorted(seen))
    return {**result,"model_id":digest(result)}


def evidence(model,catalog,report,client_id=None,samples=()):
    if report.get("scorer_version") is not None and model.get("scorer_version") != report["scorer_version"]:
        raise LPAError("Mapping scorer changed. Refit calibration for this client")
    if client_id is not None and (model.get("policy") != POLICY_VERSION or model.get("client_scope") != digest(client_id) or
                                  "sample_hashes" not in model or
                                  set(model["sample_hashes"]).intersection(map(digest,samples))):
        raise LPAError("Use a separate calibration dataset fitted for this client")
    if (model.get("format")!=1 or model.get("catalog_id")!=catalog["catalog_id"]
            or model.get("model_id")!=digest({k:v for k,v in model.items() if k!="model_id"})):
        raise LPAError("Invalid calibration identity or catalog")
    if model["holdout_calibrated_brier"]>=model["holdout_raw_brier"]:
        raise LPAError("Calibration did not improve held-out Brier score. Omit --calibration.")
    rows=[]
    for field in report["fields"]:
        if field["candidates"]:
            score=field["candidates"][0]["confidence_score"]
            b=estimate(model["blocks"],score)
            rows.append([field["path"],score,format(b["estimate"],".1%"),b["observations"]])
    return {"model_id":model["model_id"],"rows":rows}
