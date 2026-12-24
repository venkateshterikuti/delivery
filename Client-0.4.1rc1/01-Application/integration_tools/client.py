"""Application integration: reviewed mapping -> submit -> persisted polling -> result.

The transport and authentication headers are injected. No HTTP library, endpoint host,
OAuth grant, retrying POST, or executable FM connection is included.
"""
from copy import deepcopy
from dataclasses import dataclass, asdict
from decimal import Decimal
import math
import hashlib
from urllib.parse import quote
from .common import LPAError, digest
from .mapping import check_profile
from .approval import require_approval
from .fm_api import PARTY_ROLE_TYPES
from .protocol import ASSESSMENTS, RESULTS, Request, Response, TransportFailure
from .xml_tools import NS, secure_parse

ACTIVE = {'submitting', 'pending', 'retrieving', 'submission_unknown', 'retrieval_unknown',
          'client_limit_reached', 'provider_poll_limit', 'poll_too_early', 'review_required', 'credential_refresh_error'}

@dataclass(frozen=True)
class PollPolicy:
    interval_unit: str
    basis: str
    max_retrievals: int = 20
    max_elapsed_seconds: float = 300

    def __post_init__(self):
        if self.interval_unit not in ('seconds', 'milliseconds') or not isinstance(self.basis, str) or not self.basis.strip():
            raise LPAError('Polling requires an explicit interval unit and evidence/simulation basis')
        if type(self.max_retrievals) is not int or self.max_retrievals < 1:
            raise LPAError('Client retrieval budget must be positive')
        if not math.isfinite(self.max_elapsed_seconds) or self.max_elapsed_seconds <= 0:
            raise LPAError('Client elapsed-time budget must be finite and positive')

    def seconds(self, interval):
        value = Decimal(interval) / (1000 if self.interval_unit == 'milliseconds' else 1)
        if not value.is_finite() or value <= 0 or value > Decimal(str(self.max_elapsed_seconds)):
            raise LPAError('Returned interval exceeds the explicit client time budget')
        return float(value)


class AssessmentClient:
    def __init__(self, toolkit, profile, transport, headers, clock, store, policy, party_role_type=None):
        check_profile(profile, toolkit.catalog)
        require_approval(profile)
        self.toolkit, self.profile = toolkit, deepcopy(profile)
        self.transport, self.headers, self.clock = transport, headers, clock
        self.store, self.policy = store, policy
        if party_role_type is not None and party_role_type not in PARTY_ROLE_TYPES:
            raise LPAError('party_role_type must be a supported PartyRoleType when supplied')
        self.party_role_type = party_role_type
        self.identity = digest({'toolkit': toolkit.identity, 'profile': digest(profile), 'policy': asdict(policy), 'party_role_type': party_role_type})

    def now(self):
        value = self.clock.now()
        if not isinstance(value, (int, float)) or not math.isfinite(value):
            raise LPAError('Clock must supply finite seconds')
        return value

    def audit_report(self, key, operation_id=None):
        transactions = self.store.get(key)['transactions']
        if operation_id is not None:
            transactions = [t for t in transactions if t['operation_id'] == operation_id]
        return {
            'audit_report_format': 1, 'runtime_id': getattr(self, 'identity', 'local-state-audit'),
            'loan_key': {'present': True, 'value_included': False},
            'transaction_count': len(transactions),
            'transactions': [
                {
                    'state': t.get('state'), 'started_at': t.get('started_at'),
                    'retrievals': t.get('retrievals', 0), 'results_available': bool(t.get('results')),
                    'events': [{k: event.get(k) for k in ('operation', 'at', 'issue', 'state')}
                               for event in t.get('events', [])],
                }
                for t in transactions
            ],
            'redaction': {
                'values_included': False, 'identifiers_included': False, 'operation_ids_included': False,
                'async_ids_included': False, 'credentials_included': False,
                'tokens_included': False, 'raw_payloads_included': False,
            },
        }

    def snapshot(self, key, include_values=False, operation_id=None):
        record = self.store.get(key)
        if operation_id is not None:
            record['transactions'] = [t for t in record['transactions'] if t['operation_id'] == operation_id]
        if not record['transactions']:
            return {'status': 'not_started', 'transactions': [], 'submission_ready': False}
        report = deepcopy(record)
        report['status'] = report['transactions'][-1]['state']
        report.update(submission_ready=False, underwriting_approval='not_inferred',
                      timing={'unit': self.policy.interval_unit, 'basis': self.policy.basis,
                              'limits_are_client_policy': True})
        if not include_values:
            report['identifiers'] = {name: {'present': True} for name in report['identifiers']}
            for transaction in report['transactions']:
                transaction.pop('async_id', None)
                transaction.pop('operation_id', None)
                transaction['results_available'] = bool(transaction.pop('results', None))
        return report

    def submit(self, key, data, operation_id, *, resubmit=False, context=None):
        if not isinstance(operation_id, str) or not operation_id.strip():
            raise LPAError('Supply a stable local operation_id for duplicate-submission protection')
        if not isinstance(data, dict) or '__lpa' in data:
            raise LPAError('Application input must be an object without reserved __lpa data')
        require_approval(self.profile, data)
        record = self.store.get(key)
        input_id = digest(data)
        context_id = digest(context if context is not None else self.profile.get('validation_context'))
        for transaction in record['transactions']:
            if transaction['operation_id'] == operation_id:
                if transaction['input_id'] != input_id:
                    raise LPAError('Operation ID was already used with different input')
                if transaction.get('context_id') != context_id:
                    raise LPAError('Operation ID was already used with different requirement context')
                return self.snapshot(key, operation_id=operation_id)  # Never retries POST.
        if record['transactions']:
            if record['transactions'][-1]['state'] in ACTIVE:
                raise LPAError('Existing transaction must be resolved before another submission')
            if not resubmit:
                raise LPAError('Use an explicit resubmission for a loan with prior transactions')
        bound = deepcopy(data)
        bound['__lpa'] = {'lpa': [], 'aus': []}
        if self.party_role_type is not None:
            bound['__lpa']['party_role_type'] = self.party_role_type
        for kind, slot in [('lpa_loan_identifier', 'lpa'), ('aus_case_identifier', 'aus')]:
            if record['identifiers'].get(kind):
                bound['__lpa'][slot].append({'value': record['identifiers'][kind]})
        xml, report = self.toolkit.build(bound, self.profile, context)
        if xml is None:
            return {'status': 'validation_failed', 'validation': report, 'submission_ready': False}
        if record['identifiers']:
            self._verify_resubmission_ids(xml, record['identifiers'])
        now = self.now()
        transaction = {'operation_id': operation_id, 'input_id': input_id, 'context_id':context_id, 'runtime_id': self.identity,
                       'state': 'submitting', 'started_at': now, 'retrievals': 0, 'events': [],
                       'request_sha256': hashlib.sha256(xml).hexdigest()}
        record['transactions'].append(transaction)
        record = self.store.put(key, record, record['revision'])  # Persist intent before delivery.
        return self._exchange(key, record, Request('POST', ASSESSMENTS, body=xml), 'submit')

    def poll(self, key):
        require_approval(self.profile)
        record = self.store.get(key)
        if not record['transactions'] or record['transactions'][-1]['state'] != 'pending':
            return self.snapshot(key)
        transaction = record['transactions'][-1]
        if transaction['runtime_id'] != self.identity:
            raise LPAError('Pending transaction is pinned to another runtime/profile; retain its original configuration')
        now = self.now()
        if now < transaction['last_response_at']:
            raise LPAError('Clock moved backwards; polling paused')
        if (transaction['retrievals'] >= self.policy.max_retrievals or
                now - transaction['started_at'] >= self.policy.max_elapsed_seconds):
            transaction['state'] = 'client_limit_reached'
            self.store.put(key, record, record['revision'])
            return self.snapshot(key)
        if now < transaction['next_poll_at']:
            result = self.snapshot(key); result['action'] = 'wait_until_next_poll_at'; return result
        transaction['state'] = 'retrieving'
        transaction['retrievals'] += 1
        record = self.store.put(key, record, record['revision'])
        path = RESULTS + quote(transaction['async_id'], safe='')
        return self._exchange(key, record, Request('GET', path), 'retrieve')

    def _exchange(self, key, record, request, operation):
        transaction = record['transactions'][-1]
        try:
            headers = self.headers.headers(self.now())
            if not isinstance(headers, dict) or not all(isinstance(k,str) and isinstance(v,str) for k,v in headers.items()):
                raise LPAError('Header provider must return string headers')
        except Exception:
            # A failed header provider before POST cannot have submitted anything. On GET,
            # a service transaction already exists and must not be replaced by a new POST.
            transaction['state'] = 'credential_provider_error' if operation == 'submit' else 'credential_refresh_error'
            self.store.put(key, record, record['revision'])
            return self.snapshot(key)
        try:
            response = self.transport.exchange(Request(request.method, request.path, headers, request.body))
            if not isinstance(response, Response):
                raise TransportFailure()
        except Exception:
            # Delivery may have happened. Preserve intent and block automatic resubmission/retrieval.
            transaction['state'] = 'submission_unknown' if operation == 'submit' else 'retrieval_unknown'
            transaction['events'].append({'operation': operation, 'at': self.now(), 'issue': 'transport_outcome_unknown'})
            self.store.put(key, record, record['revision'])
            return self.snapshot(key)
        return self._record_response(key, record, response, operation)

    def reconcile(self, key, response, *, expected_request_sha256, correlation_review):
        """Explicitly apply an independently obtained, operator-correlated saved response."""
        record = self.store.get(key)
        if not record['transactions'] or record['transactions'][-1]['state'] not in ACTIVE - {'pending'}:
            raise LPAError('Only an interrupted or review-required transaction can be reconciled')
        transaction = record['transactions'][-1]
        if (transaction['request_sha256'] != expected_request_sha256 or
                not isinstance(correlation_review,str) or not correlation_review.strip()):
            raise LPAError('Reconciliation requires the exact request hash and explicit correlation review')
        if transaction['runtime_id'] != self.identity:
            raise LPAError('Reconciliation requires the original runtime/profile/policy')
        if not isinstance(response, Response):
            raise LPAError('Reconciliation requires a saved response')
        transaction['events'].append({'operation':'reconcile', 'at':self.now(),
                                      'correlation_review_sha256':digest(correlation_review)})
        return self._record_response(key, record, response, 'retrieve' if transaction.get('async_id') else 'submit')

    def _record_response(self, key, record, response, operation):
        transaction = record['transactions'][-1]
        now = self.now()
        try:
            analysis = self.toolkit.analyze(response.body, response.status, True)
        except (LPAError, ValueError, TypeError):
            transaction['state'] = 'review_required'
            transaction['events'].append({'operation': operation, 'at': now, 'issue': 'invalid_transport_response'})
            self.store.put(key, record, record['revision'])
            return self.snapshot(key)
        event = {'operation': operation, 'at': now, 'http_status': response.status,
                 'response_sha256': analysis['xml_sha256'], 'schema_status': analysis['schema']['status'],
                 'processing_status': analysis['processing_status'],
                 'error_codes': [e['code'] for e in analysis['errors']],
                 'issues': [e['code'] for e in analysis['issues']]}
        transaction['events'].append(event)
        transaction['last_response_at'] = now
        if analysis['schema']['status'] == 'pass':
            transaction['results'] = {key: deepcopy(analysis[key]) for key in ('loans', 'feedback', 'errors')}
        # Service limits and an early-poll error both end this polling cycle.
        # Keep the transaction protected until independently reconciled.
        codes = set(event['error_codes'])
        if (operation == 'retrieve' and analysis['schema']['status'] == 'pass'
                and analysis['processing_status'] == 'Error' and codes & {'PLP0002','PLP0004'}):
            transaction['state'] = 'provider_poll_limit' if 'PLP0004' in codes else 'poll_too_early'
            transaction.pop('next_poll_at', None)
        elif response.status != 200:
            transaction['state'] = 'transport_error'
        elif analysis['issues']:
            transaction['state'] = 'review_required'
        else:
            proposed = deepcopy(record['identifiers'])
            try:
                loans = [loan for loan in analysis['loans'] if loan['role'] == 'SubjectLoan'] or analysis['loans']
                if len(loans) > 1:
                    raise LPAError('ambiguous_loan_identity_scope')
                for loan in loans:
                    for item in loan['identifiers']:
                        value, kind = item['value'], item['kind']
                        if value and kind in proposed and proposed[kind] != value:
                            raise LPAError('conflicting_loan_identifier')
                        if value: proposed[kind] = value
                status = analysis['processing_status']
                if status == 'Partial':
                    polling = analysis['polling'][0]
                    async_id = polling['asynchronous_identifier']
                    if operation == 'retrieve' and async_id != transaction.get('async_id'):
                        raise LPAError('changed_asynchronous_identifier')
                    delay = self.policy.seconds(polling['interval_value'])
                    due = now + delay
                    if not math.isfinite(due) or due <= now:
                        raise LPAError('unrepresentable_polling_interval')
                    transaction.update(state='pending', async_id=async_id, next_poll_at=due,
                                       interval_value=polling['interval_value'])
                else:
                    transaction['state'] = {'Completed': 'completed', 'Error': 'processing_error'}[status]
                    for field in ('async_id','next_poll_at','interval_value'): transaction.pop(field,None)
                record['identifiers'] = proposed
            except LPAError as error:
                transaction['state'] = 'review_required'; event['issues'].append(str(error))
        self.store.put(key, record, record['revision'])
        return self.snapshot(key)

    @staticmethod
    def _verify_resubmission_ids(xml, expected):
        root = secure_parse(xml)
        loans = root.xpath('//mismo:LOAN[@LoanRoleType="SubjectLoan"]', namespaces=NS)
        if len(loans) != 1:
            raise LPAError('Resubmission needs one reviewed SubjectLoan mapping')
        loan = loans[0]
        values = {'lpa_loan_identifier': loan.xpath('mismo:LOAN_IDENTIFIERS/mismo:LOAN_IDENTIFIER[mismo:LoanIdentifierType="Other" and mismo:LoanIdentifierTypeOtherDescription="LoanProductAdvisor"]/mismo:LoanIdentifier/text()', namespaces=NS),
                  'aus_case_identifier': loan.xpath('mismo:UNDERWRITING/mismo:AUTOMATED_UNDERWRITINGS/mismo:AUTOMATED_UNDERWRITING/mismo:AutomatedUnderwritingCaseIdentifier/text()', namespaces=NS)}
        if any(values[k] != [v] for k,v in expected.items()):
            raise LPAError('Reviewed profile must serialize the stored loan identifiers on resubmission')
