"""Offline snapshot and optional decision editor. Authorization stays in the signed review flow."""
from collections import defaultdict
from datetime import datetime, timezone
from html import escape
from importlib.resources import files
from string import Template

from .approval import internal_sources
from .common import write_bytes, write_json
from .review_guidance import questions


def h(value):
    return escape(str(value), quote=True)


def dashboard(directory, suggestions, profile, audit, state):
    from .review_panel import panel,editor
    evidence = profile["onboarding"]
    edits,timeline,controls=panel(directory,evidence)
    review = profile.get("mapping_review", {})
    answers = profile.get("reviewed_sources", {})
    special = internal_sources(profile)
    rejected = {r["source_path"]:r["reason"] for r in state.get("rejected",[])}
    definitions, operations = defaultdict(list), defaultdict(set)
    pending_questions = questions(suggestions,profile,state)
    write_json(directory/"clarifications.json",pending_questions)
    links = {r["path"]:i for i,r in enumerate(suggestions["fields"])}
    prompts = []
    for q in pending_questions:
        path = q["path"]
        subject = f'<button data-target="field-{links[path]}">{h(path)}</button>' if path in links else h(q["topic"])
        prompts.append(f"<li>{subject} · {h(q['question'])}</li>")
    guidance = (f'<div class="card"><h2>Open questions · {len(prompts)}</h2>'
                '<small>Answer in the review or supply missing evidence. Every field still needs a decision.</small>'
                '<ol>'+"".join(prompts)+'</ol></div>') if prompts else ""
    for path,key,term,score,words,context in evidence.get("model_leads",[]):
        operations[path].add(f"Local similarity {score} · {term} · {key} · shared terms {words} · {context} · advisory only")
    for path,key,note_count,action in evidence.get("history_leads",[]):
        operations[path].add(f"Prior client choice · {key} · {note_count} reviews · {action}")
    for path,key,meaning,kind,source,conversion,reason,alternatives in evidence.get("score_details",[]):
        operations[path].add(f"Name {meaning} · Type {kind} · {source} · {conversion} · {alternatives}")
    for path,name,operation,basis,missing in evidence.get("conversion_rules",[]):
        operations[path].add(f"Proposed {name} · {operation} · {basis} · missing policy {missing}")
    for path,columns,ops,note in evidence.get("calculations",[]):
        operations[path].add(f"Computed upstream · {columns} · {ops} · {note}")
    for path,source,label,count,note in evidence.get("conversions",[]):
        operations[path].add(f"{label} · {source} · {count} records · {note}")
    for path,change,use,key in evidence.get("previous_work",[]):
        operations[path].add(f"{change} · previous review only · {use} {key} · fresh decision required")
    for path, key, term, context, words, row, definition in evidence.get("meaning", []):
        definitions[path].append(f'<p><b>{h(term)}</b> · {h(context)} · row {h(row)} · {h(key)}<br>{h(definition)}</p>')
    for row in evidence.get("services",{}).get("rows",[]):
        operations[row[0]].add(f"Declared service hop {row[1]} · {row[6]} L{row[9]} · {row[7]}.{row[8]} → {row[3]}.{row[5]}")
    for trace in evidence.get("traces", []):
        operations[trace["output"]].add(trace["path"]+" L"+str(trace["line"])+" · "+
            ".".join(filter(None,[trace.get("table"),trace.get("column")]))+" · "+
            (", ".join(trace.get("operations", [])) or trace.get("basis","SQL alias")))
    for path,term,basis,target,key,note in evidence.get("semantics",[]):
        operations[path].add(f"{basis} · {term} → {target} · {key} · {note}")
    for path,column,route,steps,transform,key,xpath,status in evidence.get("draft_lineage",[]):
        operations[path].add("Draft · "+" · ".join(v for v in (column,route,steps,transform,xpath,status) if v))
    reliability={r[0]:r for r in evidence.get("calibration",{}).get("rows",[])}
    rows=[]
    for item in suggestions["fields"]:
        path = item["path"]
        answer = answers.get(path,{})
        best = next(iter(item["candidates"]),{}) if path not in special else {}
        action = ("Rejected" if path in rejected else "Reviewed" if answer else "Internal" if path in special else "No match" if not best else
                  "Resolve" if item["draft_blocker"] else "Verify")
        detail = [rejected.get(path,""), best.get("confidence_basis",""), evidence.get("observed_formats",{}).get(path,""),
                  *sorted(operations[path.split("/")[-1]] | operations[path])]
        if best and path in reliability:
            _,_,rate,n=reliability[path]
            detail.append(f"Estimated match rate {rate} from {n} labeled training observations. Review only.")
        if best:
            detail.append("Suggested key "+best["field_key"]+" · "+best["context"]+" · "+best["format"])
        if answer.get("field_key"):
            detail.append("Selected key "+answer["field_key"])
        detail.extend("Alternative "+c["term"]+" · "+c["field_key"]+" · "+c["context"] for c in item["candidates"][1:])
        more = "".join(f"<p>{h(line)}</p>" for line in detail if line)
        if path in edits:
            more=editor(path,edits[path],special.get(path))+more
        if definitions[path]:
            more += '<h4>Workbook definitions · review only</h4>'+"".join(definitions[path])
        why = item["draft_blocker"] or best.get("confidence_basis","Review this field")
        summary = special.get(path) or best.get("term","Search the catalog")
        mark = best.get("confidence_score","—")
        rows.append((action,f'''<details data-kind="{action}" id="field-{links[path]}"><summary><code>{h(path)}</code>
<span>{h(summary)}</span><b>{h(mark)}</b><span class="pill">{action}</span>
<span>{h(answer.get("decision","Pending"))}</span></summary><section><b>{h(why)}</b>{more}</section></details>'''))
    order=["Rejected","No match","Resolve","Verify","Internal","Reviewed"]
    rows.sort(key=lambda row:order.index(row[0]))
    count = len(rows)
    pending = count - sum(k=="Reviewed" for k,_ in rows)
    missing = audit["missing_required_catalog_fields"]
    needs = "".join(f'<li>{h(m["term"])} · {h(m["field_key"])}</li>' for m in missing)
    exceptions = "".join(f'<li>UID {h(uid)} · {h(reason.replace("_"," "))}</li>'
                         for uid,reason in evidence.get("schema_exceptions",{}).items())
    for row in evidence.get("business_flow",[])[:40]:
        exceptions += "<li>"+h(" · ".join(map(str,row)))+"</li>"
    for uid,issue,original,canonical,proof,location,usage in evidence.get("resolutions",[]):
        exceptions += "<li>"+h(f"Resolved UID {uid} · {original} → {canonical} · {proof} · {location} · {usage}")+"</li>"
    for path,left,right,keys,result,missing_keys in evidence.get("sql_joins",[]):
        exceptions += "<li>"+h(f"SQL · {path} · {result} · {keys}"+(f" · Missing {missing_keys}" if missing_keys else ""))+"</li>"
    if evidence.get("graph_counts"):
        nodes, links, orm, unresolved = evidence["graph_counts"]
        exceptions += f"<li>Dependency graph · {nodes} files · {links} edges · {orm} ORM declarations · {unresolved} external or unresolved imports. See dependency-graph.json.</li>"
        exceptions += "".join("<li>"+h(" · ".join(map(str,row)))+"</li>" for row in evidence.get("orm",[])[:30])
    for module,score,shared in evidence.get("model_modules",[]):
        exceptions += "<li>"+h(f"Outside resolved graph · {module} · similarity {score} · {shared}")+"</li>"
    regression = evidence.get("regression")
    if regression:
        exceptions += "<li>Previous review · "+h(regression["status"].replace("_"," "))+"</li>"
        exceptions += "".join("<li>"+h(" · ".join(change))+"</li>" for change in regression["differences"])
    filters = "".join(f'<button aria-pressed="{str(k=="All").lower()}">{k}</button>' for k in ["All",*order])
    checks = [("Mapping review", review.get("spreadsheet_status","Pending")),
              ("Binding preview", "Confirmed" if review.get("binding_sha256") else
               "Pending" if profile.get("generation") else "Client template"),
              ("Workflow change", state.get("code_decision", "Pending" if evidence.get("plan_id") else "No plan")),
              ("Reviewer signature", "Verified" if str(state.get("verification","")).startswith("ed25519:")
               else "Required" if evidence.get("reviewers_id") else "Workbook only"),
              ("Samples validated",str(state.get("validated_samples",0))+" / "+str(evidence.get("sample_count",1)))]
    status = state.get("status","PENDING_REVIEW")
    stage = "Approved for this plan" if state.get("can_apply") else "Apply blocked"
    if state.get("build_required"):
        stage = "Signed build results required before apply"
    if (directory/"rollback.json").exists():
        stage = "Rolled back"
    elif (directory/"receipt.json").exists():
        stage = "Already applied"
    template=Template(files("integration_tools").joinpath("templates","dashboard.txt").read_text(encoding="utf-8"))
    page=template.substitute(panel=guidance+timeline+controls,client=h(profile["client_id"]), language=h(evidence["repository"]["language"]),
        workflow=h(evidence["repository"]["workflow_file"]), when=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        status=h(status.replace("_"," ").capitalize()), stage=stage, actions=filters,
        gates="".join(f"<div>{h(k)}<b>{h(v)}</b></div>" for k,v in checks), count=count, pending=pending,
        missing=len(missing), unmatched=sum(k=="No match" for k,_ in rows),
        body="".join(r for _,r in rows), needs=needs, exceptions=exceptions,
        guidance=h(state.get("next") or state.get("reason") or "Review decisions and the proposed source diff in the private review directory."))
    write_bytes(directory/"dashboard.html",page.encode())
