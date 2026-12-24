"""Export structured diagnostics through an allowlist, never raw headers or payloads."""
import hashlib
import re
from .common import LPAError
from . import __version__

STATES={'not_started','validation_failed','pending','completed','processing_error','transport_error',
        'review_required','submission_unknown','retrieval_unknown','client_limit_reached','credential_provider_error',
        'submitting','retrieving','credential_refresh_error'}

ISSUES={'non_200_stop_retrieval_for_this_transaction','invalid_xml','unexpected_response_envelope',
        'expected_one_mismo_message','response_xsd_failed','unrecognized_or_ambiguous_deal_marker',
        'expected_one_response_deal','ambiguous_or_missing_status_fields','ambiguous_or_missing_error_code',
        'ambiguous_loan_identifier_fields','processing_status_missing','processing_status_unknown_or_conflicting',
        'ambiguous_or_missing_polling_fields','invalid_polling_interval','partial_response_requires_one_polling_identifier',
        'terminal_response_contains_polling_details','completed_response_contains_errors_review_required',
        'ambiguous_loan_identity_scope','conflicting_loan_identifier','changed_asynchronous_identifier',
        'invalid_transport_response','transport_outcome_unknown'}

def export_feedback(report):
    if not isinstance(report,dict) or report.get('status') not in STATES:
        raise LPAError('Feedback export expects a structured assessment-client report, not arbitrary logs')
    transactions=[]
    for transaction in report.get('transactions',[]):
        events=[]
        for event in transaction.get('events',[]):
            item={}
            if event.get('operation') in ('submit','retrieve','reconcile'):item['operation']=event['operation']
            status=event.get('http_status')
            if type(status) is int and 100<=status<=599:item['http_status']=status
            if event.get('schema_status') in ('pass','fail','not_run','unavailable'):item['schema_status']=event['schema_status']
            if event.get('processing_status') in ('Partial','Completed','Error','unknown'):item['processing_status']=event['processing_status']
            item['error_codes']=[code if isinstance(code,str) and re.fullmatch(r'PLP[0-9]{4}',code) else
                                 'unknown-sha256:'+hashlib.sha256(str(code).encode()).hexdigest() for code in event.get('error_codes',[])]
            issues=list(event.get('issues',[]))
            if event.get('issue'):issues.append(event['issue'])
            item['issues']=[code if isinstance(code,str) and code in ISSUES else
                            'unknown-sha256:'+hashlib.sha256(str(code).encode()).hexdigest() for code in issues]
            events.append(item)
        transactions.append({'state':transaction.get('state') if transaction.get('state') in STATES else 'unknown','events':events})
    validation={}
    if report.get('status')=='validation_failed':
        source=report.get('validation',{})
        requirements=source.get('requirements',{})
        for key,part in [('schema_status',source.get('schema',{})),('requirements_status',requirements)]:
            if part.get('status') in ('pass','fail','review_required','not_run'):validation[key]=part['status']
        # Only numeric catalog UIDs and fixed outcome words are exported. No
        # scope paths, supplied values, fact names, review notes or input hashes.
        validation['fields']=[{'uid':r['uid'],'status':r['status']}
            for r in requirements.get('results',[]) if r.get('status') in ('fail','review_required')
            and isinstance(r.get('uid'),str) and re.fullmatch(r'[0-9]{1,3}(?:\.[0-9]{1,2})?',r['uid'])]
        validation['unresolved_fact_count']=len(requirements.get('unresolved_facts',[]))
    return {'feedback_format':1,'toolkit_version':__version__,'status':report['status'],'transactions':transactions,
            'validation':validation,
            'payloads_included':False,'credentials_included':False,'identifiers_included':False,
            'limitations':['This export summarizes client-runtime reports only; it does not sanitize arbitrary external log files.',
                           'No files are uploaded or messages sent. Review the local artifact before sharing.']}
