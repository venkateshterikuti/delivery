"""Replay local response fixtures; no requests, sleep, authentication or network hooks."""
from copy import deepcopy
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from .common import LPAError
from .responses import analyze_response


def timestamp(value):
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if result.utcoffset() is None:
            raise ValueError
        return result
    except (ValueError, TypeError, AttributeError):
        raise LPAError("Replay timestamps must be ISO datetimes with a timezone") from None


def replay(scenario, directory, reference, include_values=False, schema=None, feedback_reference=None,
           response_field_reference=None):
    if scenario.get("scenario_format") != 1 or not isinstance(scenario.get("events"), list):
        raise LPAError("Replay requires scenario_format 1 and an events array")
    if not 1 <= len(scenario["events"]) <= 1000:
        raise LPAError("Replay accepts 1-1000 saved events; this is a local resource limit")
    timing = scenario.get("timing", {})
    unit = timing.get("unit")
    if unit not in (None, "seconds", "milliseconds") or (unit and not timing.get("basis")):
        raise LPAError("Timing needs a supported unit and an explicit simulation/evidence basis")
    identifiers = deepcopy(scenario.get("initial_identifiers", {}))
    kinds = {"lpa_loan_identifier", "aus_case_identifier"}
    if (not isinstance(identifiers, dict) or set(identifiers) - kinds or
            any(not isinstance(v, str) or not v.strip() for v in identifiers.values())):
        raise LPAError("Initial identifiers must be nonblank strings of supported kinds")
    active = None
    transactions, results, previous_time = [], [], None
    for index, event in enumerate(scenario["events"]):
        if not isinstance(event, dict) or event.get("operation") not in ("submit", "retrieve"):
            raise LPAError("Every replay event requires operation submit or retrieve")
        when = timestamp(event.get("observed_at"))
        if previous_time is not None and when < previous_time:
            raise LPAError("Replay events must be in chronological order")
        previous_time = when
        row = {"event": index + 1, "operation": event["operation"], "observed_at": event["observed_at"],
               "issues": [], "applied": False}
        if event["operation"] == "submit":
            if active is not None and active["state"] == "pending":
                row["issues"].append("unfinished_transaction_before_new_submission")
        elif active is None or active["state"] != "pending":
            row["issues"].append("no_pending_transaction")
        elif unit:
            elapsed = Decimal(str((when - timestamp(active["last_response_at"])).total_seconds()))
            interval = Decimal(active["interval_value"]) / (1000 if unit == "milliseconds" else 1)
            if elapsed < interval:
                row["issues"].append("retrieval_before_supplied_interval")
        if row["issues"]:
            results.append(row)
            continue
        response_path = (Path(directory) / event["response"]).resolve()
        response = analyze_response(response_path.read_bytes(), reference, event.get("http_status", 200), True, schema,
                                    feedback_reference, response_field_reference)
        row.update(response_sha256=response["xml_sha256"], processing_status=response["processing_status"],
                   schema_status=response["schema"]["status"], http_status=response["http_status"])
        # A non-200 result terminates retrieval, preserving persistent loan identities.
        if response["http_status"] != 200:
            if event["operation"] == "submit":
                active = {"transaction": len(transactions) + 1, "state": "transport_error"}
                transactions.append(active)
            else:
                active["state"] = "transport_error"
            row["issues"].append("non_200_stop_retrieval_for_this_transaction")
            row["applied"] = True
            results.append(row)
            continue
        row["issues"].extend(i["code"] for i in response["issues"])
        proposed = deepcopy(identifiers)
        subject = [r for r in response["loans"] if r["role"] == "SubjectLoan"]
        loans = subject if subject else response["loans"]
        if len(loans) > 1:
            row["issues"].append("ambiguous_loan_identity_scope")
        elif loans:
            for item in loans[0]["identifiers"]:
                key, value = item["kind"], item["value"]
                if not value:
                    continue  # Missing/blank identity must never delete a stored identity.
                if key in proposed and proposed[key] != value:
                    row["issues"].append("conflicting_loan_identifier")
                else:
                    proposed[key] = value
        poll = response["polling"][0] if len(response["polling"]) == 1 else None
        if (event["operation"] == "retrieve" and poll and
                poll.get("asynchronous_identifier") != active.get("asynchronous_identifier")):
            row["issues"].append("changed_asynchronous_identifier")
        if row["issues"]:
            results.append(row)
            continue
        identifiers = proposed
        if event["operation"] == "submit":
            active = {"transaction": len(transactions) + 1, "state": "new", "responses": 0}
            transactions.append(active)
        active["responses"] += 1
        active["last_response_at"] = event["observed_at"]
        state = response["processing_status"]
        active["state"] = {"Partial": "pending", "Completed": "completed", "Error": "processing_error"}[state]
        if state == "Partial":
            active.update(asynchronous_identifier=poll["asynchronous_identifier"], interval_value=poll["interval_value"])
        else:
            active.pop("interval_value", None)
            active.pop("asynchronous_identifier", None)
        row["applied"] = True
        results.append(row)
    output = {"replay_format": 1, "mode": "offline_saved_exchange_replay", "network_calls": 0,
              "status": "review_required" if any(r["issues"] for r in results) else "replayed",
              "timing": {"unit": unit, "basis": timing.get("basis"),
                         "enforced": unit is not None, "source_default_inferred": False},
              "loan_identifiers": identifiers, "transactions": transactions, "events": results,
              "service_acceptance": "not_tested", "values_included": include_values,
              "limitations": ["No service polling limit or interval units are hardcoded.",
                              "Replay verifies local state transitions, not live service behavior.",
                              "Response wrapper XSD verification is separate from semantic interpretation."]}
    if not include_values:
        output["loan_identifiers"] = {k: {"present": True} for k in identifiers}
        for transaction in transactions:
            if "asynchronous_identifier" in transaction:
                transaction["asynchronous_identifier"] = "[omitted]"
    return output
