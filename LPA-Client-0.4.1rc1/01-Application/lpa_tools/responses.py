"""Interpret saved LPA responses. This module contains no transport implementation."""
import hashlib
from decimal import Decimal, InvalidOperation

from .common import LPAError
from .xml_tools import NS, qname, secure_parse

RESPONSE_NS = "http://www.freddiemac.com/lpa/LPALoanAssessmentServiceResponse/schemas"
RESPONSE_ROOT = f"{{{RESPONSE_NS}}}LPALoanAssessmentServiceResponse"
DEALS = "mismo:MESSAGE/mismo:DEAL_SETS/mismo:DEAL_SET/mismo:DEALS/mismo:DEAL"
MARKER = "mismo:ABOUT_VERSIONS/mismo:ABOUT_VERSION/mismo:DataVersionName"
POLLING = ("mismo:MESSAGE/mismo:DEAL_SETS/mismo:DEAL_SET_SERVICES/"
           "mismo:DEAL_SET_SERVICE/mismo:EXTENSION/mismo:OTHER/"
           "lpa:DEAL_SET_SERVICE_EXTENSION/lpa:DEAL_SET_SERVICE_DETAIL")
SOURCE = {"document": "LPA S2S Technical User Guide, January 29, 2026",
          "sections": ["V.A.1-8", "IV asynchronous result retrieval"],
          "basis": "Technical User Guide and MISMO element definitions"}


def nodes(node, path):
    return node.xpath(path, namespaces=NS)


def text(node, path):
    found = nodes(node, path)
    return (found[0].text or "").strip() if len(found) == 1 else ""


def error_lookup(reference, code):
    if not reference or reference.get("reference_format") != 1:
        raise LPAError("A supported error reference is required")
    code = str(code)
    found = next((r for r in reference["processing_error_codes"] if r["code"] == code), None)
    http = next((r for r in reference.get("http_status_codes", []) if r["code"] == code), None)
    if http:
        return {"known": True, "kind": "http_status", "explanation": http["description"],
                "possible_component": http["component_summary"], "source": reference["source"],
                "dictionary_coverage": "partial", "root_cause": "requires_saved_exchange_review"}
    return {"known": found is not None,
            "explanation": found["summary"] if found else "Not in the supplied partial error reference.",
            "source": reference["source"], "dictionary_coverage": "partial"}


def feedback_lookup(feedback_reference, code):
    if not feedback_reference or feedback_reference.get("reference_format") != 1:
        raise LPAError("A supported feedback reference is required")
    matches = [r for r in feedback_reference["production_messages"] if r["code"] == str(code).strip()]
    base = {"source": feedback_reference["source"], "dictionary_coverage": "partial"}
    if not matches:
        return {**base, "known": False, "explanation": "Not in the supplied feedback-messages reference."}
    if len(matches) > 1:
        return {**base, "known": True, "ambiguous": True,
                "explanation": "Multiple feedback-messages entries share this code. Review the saved exchange."}
    found = matches[0]
    return {**base, "known": True, "category": found.get("category"), "explanation": found.get("message_text"),
            "criticality": found.get("message_criticality"), "action_type": found.get("action_type")}


def response_field_coverage(response_field_reference, observed_nodes):
    if not response_field_reference or response_field_reference.get("reference_format") != 1:
        raise LPAError("A supported response field reference is required")
    fields = response_field_reference.get("fields")
    if not isinstance(fields, list) or not fields:
        raise LPAError("A response field reference with fields is required")

    def local_name(value):
        return value.rsplit("}", 1)[-1].rsplit(":", 1)[-1]

    observed_names = {local_name(node["name"]) for node in observed_nodes}
    observed, unobserved, review_required = [], [], []
    for field in fields:
        item = {"id": field["id"], "name": field["name"], "observed": local_name(field["name"]) in observed_names,
                "interpretation_status": field["interpretation_status"]}
        (observed if item["observed"] else unobserved).append(item)
        if field["interpretation_status"] == "review_required":
            review_required.append(field["id"])
    return {"status": "metadata_only", "reference_type": "response_field_inventory",
            "reference_release": response_field_reference["release"], "fields_total": len(fields),
            "fields_observed": observed, "fields_unobserved": unobserved, "review_required": review_required,
            "matching_basis": "XML local-name presence; not semantic interpretation"}


def analyze_response(data, reference, http_status=200, include_values=False, schema=None, feedback_reference=None,
                     response_field_reference=None):
    if type(http_status) is not int or not 100 <= http_status <= 599:
        raise LPAError("HTTP status must be an integer from 100 to 599")
    report = {"response_report_format": 1, "source": SOURCE,
              "xml_sha256": hashlib.sha256(data).hexdigest(),
              "http_status": http_status, "transport": "ok" if http_status == 200 else "error",
              "schema": {"status": "unavailable"}, "processing_status": "unknown",
              "underwriting_approval": "not_inferred", "values_included": include_values,
              "request_deals": [], "response_deals": [], "unclassified_deals": [],
              "statuses": [], "errors": [], "feedback": [], "loans": [], "polling": [],
              "issues": [], "observed_nodes": [], "interpretation_status": "review_required"}

    def issue(code, node=None):
        item = {"code": code}
        if node is not None:
            item["path"] = node.getroottree().getpath(node)
        report["issues"].append(item)

    if http_status != 200:
        issue("non_200_stop_retrieval_for_this_transaction")
        report["transport_diagnosis"] = error_lookup(reference, str(http_status))
    try:
        root = secure_parse(data)
    except LPAError:
        report["xml"] = "invalid"
        issue("invalid_xml")
        return report
    report["xml"] = "well_formed"
    if root.tag != RESPONSE_ROOT:
        issue("unexpected_response_envelope")
        return report
    if len(nodes(root, "mismo:MESSAGE")) != 1:
        issue("expected_one_mismo_message")
        return report
    if schema is not None:
        valid = schema.validate(root)
        report["schema"] = {"status": "pass" if valid else "fail",
                            "issues": [{"code": e.type_name, "path": e.path, "line": e.line}
                                       for e in schema.error_log]}
        if not valid:
            issue("response_xsd_failed")
    tree = root.getroottree()
    # Inventory preserves unknown/repeated nodes without interpreting local-name lookalikes.
    report["observed_nodes"] = [{"path": tree.getpath(n), "name": n.tag}
                                for n in root.iter() if isinstance(n.tag, str)]
    if response_field_reference is not None:
        report["response_field_coverage"] = response_field_coverage(response_field_reference, report["observed_nodes"])
    response_deals = []
    for deal in nodes(root, DEALS):
        markers = [(n.text or "").strip() for n in nodes(deal, MARKER)]
        path = tree.getpath(deal)
        if markers == ["LPA_REQUEST"]:
            report["request_deals"].append(path)
        elif markers == ["LPA_RESPONSE"]:
            report["response_deals"].append(path)
            response_deals.append(deal)
        else:
            report["unclassified_deals"].append(path)
            issue("unrecognized_or_ambiguous_deal_marker", deal)
    if len(response_deals) != 1:
        issue("expected_one_response_deal")
    for deal in response_deals:
        for status in nodes(deal, "mismo:SERVICES/mismo:SERVICE/mismo:STATUSES/mismo:STATUS"):
            if any(len(nodes(status, p)) != 1 for p in ("mismo:StatusName", "mismo:StatusCode")):
                issue("ambiguous_or_missing_status_fields", status)
            name, code = text(status, "mismo:StatusName"), text(status, "mismo:StatusCode")
            processing = name == "Processing"
            row = {"path": tree.getpath(status), "is_processing": processing,
                   "code": code if processing and code in ("Partial", "Completed", "Error") else "unknown"}
            if include_values:
                row.update(source_name=name, source_code=code)
            report["statuses"].append(row)
        for error in nodes(deal, "mismo:SERVICES/mismo:SERVICE/mismo:ERRORS/mismo:ERROR/"
                                "mismo:ERROR_MESSAGES/mismo:ERROR_MESSAGE"):
            if len(nodes(error, "mismo:ErrorMessageCode")) != 1:
                issue("ambiguous_or_missing_error_code", error)
            code = text(error, "mismo:ErrorMessageCode")
            row = {"path": tree.getpath(error), "code": code, **error_lookup(reference, code)}
            if include_values:
                row.update(category=text(error, "mismo:ErrorMessageCategoryCode"),
                           text=text(error, "mismo:ErrorMessageText"),
                           action=text(error, "mismo:EXTENSION/mismo:OTHER/lpa:ERROR_MESSAGE_EXTENSION/"
                                             "lpa:ErrorMessageActionDescription"),
                           criticality=text(error, "mismo:EXTENSION/mismo:OTHER/lpa:ERROR_MESSAGE_EXTENSION/"
                                                  "lpa:ErrorMessageCriticalityDescription"))
            report["errors"].append(row)
        for value in nodes(deal, ".//lpa:AutomatedUnderwritingSystemMessageValue"):
            code = (value.text or "").strip()
            if feedback_reference is not None:
                row = {"path": tree.getpath(value), "code": code, **feedback_lookup(feedback_reference, code)}
            else:
                row = {"path": tree.getpath(value), "code": code, "known": None,
                       "explanation": "No feedback reference supplied.", "dictionary_coverage": "unavailable"}
            if include_values:
                row["record"] = [{"name": n.tag, "value": n.text} for n in value.getparent().iter()
                                 if isinstance(n.tag, str) and len(n) == 0]
            report["feedback"].append(row)
        for loan in nodes(deal, "mismo:LOANS/mismo:LOAN"):
            identifiers = []
            for ident in nodes(loan, "mismo:LOAN_IDENTIFIERS/mismo:LOAN_IDENTIFIER"):
                if any(len(nodes(ident, p)) > 1 for p in ("mismo:LoanIdentifier", "mismo:LoanIdentifierType",
                                                        "mismo:LoanIdentifierTypeOtherDescription")):
                    issue("ambiguous_loan_identifier_fields", ident)
                if (text(ident, "mismo:LoanIdentifierType") == "Other" and
                        text(ident, "mismo:LoanIdentifierTypeOtherDescription") == "LoanProductAdvisor"):
                    identifiers.append({"kind": "lpa_loan_identifier", "value": text(ident, "mismo:LoanIdentifier"),
                                        "path": tree.getpath(ident)})
            for aus in nodes(loan, "mismo:UNDERWRITING/mismo:AUTOMATED_UNDERWRITINGS/mismo:AUTOMATED_UNDERWRITING"):
                for ident in nodes(aus, "mismo:AutomatedUnderwritingCaseIdentifier"):
                    identifiers.append({"kind": "aus_case_identifier", "value": (ident.text or "").strip(),
                                        "path": tree.getpath(ident)})
            if not include_values:
                identifiers = [{"kind": r["kind"], "path": r["path"], "present": bool(r["value"])}
                               for r in identifiers]
            role = loan.get("LoanRoleType")
            row = {"path": tree.getpath(loan), "role": role if role in ("SubjectLoan", "RelatedLoan") else "unknown",
                   "identifiers": identifiers}
            if include_values:
                row["underwriting_results"] = [{"path": tree.getpath(n), "name": n.tag, "value": n.text}
                    for n in nodes(loan, "mismo:UNDERWRITING/mismo:AUTOMATED_UNDERWRITINGS/"
                                        "mismo:AUTOMATED_UNDERWRITING/*") if len(n) == 0]
            report["loans"].append(row)
    codes = [r["code"] for r in report["statuses"] if r["is_processing"]]
    if not codes:
        issue("processing_status_missing")
    elif len(set(codes)) != 1 or codes[0] == "unknown":
        issue("processing_status_unknown_or_conflicting")
    elif len(response_deals) == 1:
        report["processing_status"] = codes[0]
    for poll in nodes(root, POLLING):
        identifiers = [(n.text or "").strip() for n in nodes(poll, "lpa:AsynchronousIdentifier")]
        intervals = [(n.text or "").strip() for n in nodes(poll, "lpa:PollingIntervalValue")]
        row = {"path": tree.getpath(poll), "identifier_present": bool(identifiers and identifiers[0]),
               "interval_unit": "not_confirmed"}
        if len(identifiers) != 1 or len(intervals) != 1:
            issue("ambiguous_or_missing_polling_fields", poll)
        raw = intervals[0] if len(intervals) == 1 else ""
        try:
            number = Decimal(raw)
            if not number.is_finite() or number <= 0:
                raise InvalidOperation
            row["interval_value"] = str(number)
        except InvalidOperation:
            issue("invalid_polling_interval", poll)
        if include_values:
            row["asynchronous_identifier"] = identifiers[0] if len(identifiers) == 1 else ""
        report["polling"].append(row)
    if report["processing_status"] == "Partial":
        if len(report["polling"]) != 1 or not report["polling"][0]["identifier_present"]:
            issue("partial_response_requires_one_polling_identifier")
    elif report["processing_status"] in ("Completed", "Error") and report["polling"]:
        issue("terminal_response_contains_polling_details")
    if report["processing_status"] == "Completed" and report["errors"]:
        issue("completed_response_contains_errors_review_required")
    report["interpretation_status"] = "interpreted" if not report["issues"] else "review_required"
    report["next_step"] = ("review_transport_error" if http_status != 200 else
                           "review_response" if report["issues"] else
                           {"Partial": "retain_identifier_and_response_interval", "Completed": "review_service_results",
                            "Error": "review_error_records"}.get(report["processing_status"], "review_response"))
    return report
