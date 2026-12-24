"""Offline decision staging. Workbook import, preview verification and trusted signing remain mandatory."""
from collections import Counter
from datetime import datetime, timezone
from html import escape
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from openpyxl import load_workbook

from .common import LPAError, digest, file_hash, read_json, write_bytes, write_json
from .gaps import import_review_workbook


def history(directory):
    path=directory/"review-history.json"
    if not path.exists():
        return []
    events=read_json(path)
    previous=None
    if not isinstance(events,list) or not events:
        raise LPAError("Invalid review history")
    for event in events:
        if not isinstance(event,dict) or event.get("previous")!=previous or event.get("id")!=digest({k:v for k,v in event.items() if k!="id"}):
            raise LPAError("Review history changed")
        previous=event["id"]
    if events[-1]["after"]!=file_hash(directory/"review.xlsx"):
        raise LPAError("Workbook differs from staged history. Use a fresh review.")
    return events


def stage(directory, payload, keys, catalog):
    directory=Path(directory).resolve()
    workbook=directory/"review.xlsx"
    if not keys:
        raise LPAError("Dashboard editing requires trusted Ed25519 reviewers")
    if any((directory/name).exists() for name in ("approved.json","receipt.json","approval-request.json","rollback.json")):
        raise LPAError("Review is locked. Start a fresh session.")
    if not isinstance(payload,dict) or set(payload)!={"workbook","reviewer","mapping","workflow","binding","rows"}:
        raise LPAError("Invalid decision export")
    draft=read_json(directory/"draft.json")
    suggestions=read_json(directory/"suggestions.json")
    if draft["onboarding"].get("reviewers_id")!=digest(keys) or payload["reviewer"] not in keys:
        raise LPAError("Unknown reviewer or changed policy")
    before=file_hash(workbook)
    if payload["workbook"]!=before:
        raise LPAError("Stale dashboard. Refresh by rerunning onboarding.")
    log=history(directory)
    if log and log[-1]["reviewer"]!=payload["reviewer"]:
        raise LPAError("Reviewer changed. Start a fresh session.")
    choices={"PENDING_REVIEW","APPROVED","REJECTED"}
    if payload["mapping"] not in choices or payload["workflow"] not in choices:
        raise LPAError("Unsupported review status")
    if payload["mapping"]=="APPROVED" and payload["workflow"]!="APPROVED":
        raise LPAError("Keep mapping status pending until the workflow is explicitly approved")
    binding=payload["binding"]
    preview=directory/"binding-preview.json"
    if binding and (not preview.is_file() or binding!=file_hash(preview)):
        raise LPAError("Verify the exact binding preview first")
    book=load_workbook(workbook)
    def assign(cell,value):
        if not isinstance(value,str) or len(value)>32767:
            raise LPAError("Invalid decision cell")
        cell.value=value
        cell.data_type="s"
    try:
        sheet=book["Mapping review"]
        if "Workflow change" not in book or "Binding review" not in book:
            raise LPAError("Dashboard edits require generated bindings and a workflow plan")
        rows=payload["rows"]
        if not isinstance(rows,dict) or set(rows)!={row[1].value for row in list(sheet.rows)[2:]}:
            raise LPAError("Decision export must cover every source")
        for row in list(sheet.rows)[2:]:
            item=rows[row[1].value]
            if not isinstance(item,list) or len(item)!=3:
                raise LPAError("Malformed decision")
            for cell,value in zip(row[8:11],item):
                assign(cell,value)
        assign(sheet["D1"],payload["reviewer"])
        assign(sheet["B1"],payload["mapping"])
        assign(book["Workflow change"]["B1"],payload["workflow"])
        assign(book["Binding review"]["B1"],binding)
        buf=BytesIO()
        book.save(buf)
    finally:
        book.close()
    with TemporaryDirectory() as tmp:
        path=Path(tmp)/"review.xlsx"
        path.write_bytes(buf.getvalue())
        result=import_review_workbook(path,suggestions,draft,catalog,require_catalog=True)
        if result["rejected"] or (result["unresolved"] and payload["mapping"]=="APPROVED"):
            raise LPAError("Invalid or incomplete mapping decisions. Check keys, internal uses and rationales.")
        after=file_hash(path)
    event={"previous":log[-1]["id"] if log else None,"before":before,"after":after,
           "time":datetime.now(timezone.utc).isoformat(),"reviewer":payload["reviewer"],
           "mapping":payload["mapping"],"workflow":payload["workflow"],"binding":binding,
           "counts":dict(Counter(r[0] or "pending" for r in rows.values())),"export":digest(payload)}
    event["id"]=digest(event)
    lock=directory/".stage-lock"
    lock.touch(exist_ok=False)
    try:
        if (file_hash(workbook)!=before or history(directory)!=log or
                any((directory/name).exists() for name in ("approval-request.json","approved.json","rollback.json"))):
            raise LPAError("Review changed during staging")
        original=workbook.read_bytes()
        write_bytes(workbook,buf.getvalue())
        try:
            write_json(directory/"review-history.json",log+[event])
        except Exception:
            write_bytes(workbook,original)
            raise
    finally:
        lock.unlink(missing_ok=True)
    return {"status":"STAGED","can_apply":False,"event":event["id"],
            "next":"Repeat onboarding. External Ed25519 signature is required for authorization."}


def panel(directory,evidence):
    if not evidence.get("reviewers_id") or not evidence.get("plan_id"):
        return {}, "", ""
    events=history(directory)
    audit="".join(f'<li>{escape(e["time"])} · {escape(e["reviewer"])} · {escape(e["mapping"])} · '
                  f'{escape(e["workflow"])} · {escape(e["id"][:12])}</li>' for e in events)
    timeline=f'<details><summary>Staging history ({len(events)})</summary><ul>{audit}</ul></details>'
    if any((directory/name).exists() for name in ("approval-request.json","approved.json","rollback.json")):
        return {},timeline,""
    path=directory/"review.xlsx"
    book=load_workbook(path,read_only=True)
    try:
        if "Binding review" not in book:
            return {},timeline,""
        rows=list(book["Mapping review"].values)
        current={r[1]:[str(v or "") for v in r[8:11]] for r in rows[2:]}
        options="".join(f'<option value="{escape(r[0])}">{escape(r[1])} · {escape(r[2] or "")}</option>'
                        for r in list(book["Catalog"].values)[1:])
        def status(name,value):
            return '<select id="'+name+'">'+"".join('<option'+(" selected" if k==value else "")+'>'+k+'</option>'
                   for k in ("PENDING_REVIEW","APPROVED","REJECTED"))+'</select>'
        controls=f"""<div id="stage" data-workbook="{file_hash(path)}"><h2>Prepare reviewer decisions</h2>
<p>Expand each field below to select a decision and provide a reason. Check workflow.diff and the exact binding preview separately. Export for local staging. Only a verified external signature can authorize the plan.</p>
<div class="filters"><label>Reviewer <input id="reviewer" value="{escape(rows[0][3] or '')}"></label>
<label>Mappings {status('mapping',rows[0][1])}</label><label>Workflow {status('workflow',book['Workflow change']['B1'].value)}</label>
<label>Verified preview SHA-256 <input id="binding" autocomplete="off"></label>
<button type="button" id="export">Export decisions</button><small id="progress" aria-live="polite"></small></div><datalist id="catalog">{options}</datalist></div>"""
        return current,timeline,controls
    finally:
        book.close()


def editor(path,values,internal):
    decision,key,reason=values
    choices=["",internal] if internal else ["","confirm","exclude"]
    options="".join(f'<option value="{c}"'+(" selected" if c==decision else "")+">"+(c or "Pending")+"</option>" for c in choices)
    return f"""<div class="filters" data-edit="{escape(path)}"><label>Decision <select>{options}</select></label>
<label>Catalog key <input list="catalog" value="{escape(key)}" {'disabled' if internal else ''}></label>
<label>Rationale <input value="{escape(reason)}"></label></div>"""
