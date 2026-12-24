"""In-process FM-shaped simulator. No sockets, URLs, HTTP client or OAuth grant.

HTTP methods/resource paths and XML come from supplied documentation. Authentication
header name, token issuance, timing unit, fault schedules and underwriting text are
explicit test assumptions, not assertions about the real FM service.
"""
from copy import deepcopy
from dataclasses import dataclass
import math
from urllib.parse import unquote
from lxml import etree
from .common import LPAError
from .protocol import ASSESSMENTS, RESULTS, Request, Response, TransportFailure
from .responses import RESPONSE_ROOT
from .xml_tools import NS, qname, secure_parse

MOCK_HEADER = 'X-Mock-LPA-Token'
SCENARIOS = ('happy', 'processing_error', 'http_400', 'unauthorized', 'rate_limit', 'server_error',
             'malformed', 'timeout_submit', 'timeout_get', 'identifier_conflict', 'partial_forever')

class VirtualClock:
    def __init__(self, start=0.0): self.value = float(start)
    def now(self): return self.value
    def advance(self, seconds):
        if not math.isfinite(seconds) or seconds < 0: raise LPAError('Invalid simulated elapsed time')
        self.value += seconds

class MockIdentityProvider:
    def __init__(self, ttl=20):
        if not math.isfinite(ttl) or ttl <= 0: raise LPAError('Mock token TTL must be positive')
        self.ttl, self.issued, self.tokens = ttl, 0, {}
    def issue(self, now):
        self.issued += 1
        token = f'mock-only-token-{self.issued}'
        self.tokens[token] = now + self.ttl
        return token, self.tokens[token]
    def accepts(self, headers, now):
        return self.tokens.get(headers.get(MOCK_HEADER,''), -1) > now

class MockHeaderProvider:
    def __init__(self, identity): self.identity, self.token, self.expires_at = identity, None, -1
    def headers(self, now):
        if now >= self.expires_at:
            self.token, self.expires_at = self.identity.issue(now)
        return {MOCK_HEADER: self.token}


def element(parent, tag, text=None, **attrs):
    node = etree.SubElement(parent, qname(tag), **attrs)
    if text is not None: node.text = str(text)
    return node


def response_xml(status, identifiers=None, async_id=None, interval=None, errors=(), echo=None):
    root = etree.Element(RESPONSE_ROOT, nsmap={None:NS['mismo'], 'lparspns':RESPONSE_ROOT[1:].split('}')[0], 'lpa':NS['lpa']})
    sets = element(element(root,'MESSAGE'),'DEAL_SETS')
    deals = element(element(sets,'DEAL_SET'),'DEALS')
    # The response appears before the echoed request to exercise marker-based selection.
    deal = element(deals,'DEAL')
    element(element(element(deal,'ABOUT_VERSIONS'),'ABOUT_VERSION'),'DataVersionName','LPA_RESPONSE')
    if identifiers:
        loan = element(element(deal,'LOANS'),'LOAN',LoanRoleType='SubjectLoan')
        if identifiers.get('lpa_loan_identifier'):
            identifier = element(element(loan,'LOAN_IDENTIFIERS'),'LOAN_IDENTIFIER')
            element(identifier,'LoanIdentifier',identifiers['lpa_loan_identifier'])
            element(identifier,'LoanIdentifierType','Other')
            element(identifier,'LoanIdentifierTypeOtherDescription','LoanProductAdvisor')
        if identifiers.get('aus_case_identifier'):
            aus = element(element(element(loan,'UNDERWRITING'),'AUTOMATED_UNDERWRITINGS'),'AUTOMATED_UNDERWRITING')
            element(aus,'AutomatedUnderwritingCaseIdentifier',identifiers['aus_case_identifier'])
            if status == 'Completed':
                element(aus,'AutomatedUnderwritingEvaluationStatusDescription','SYNTHETIC MOCK RESULT; no underwriting decision')
    service = element(element(deal,'SERVICES'),'SERVICE')
    if errors:
        records = element(service,'ERRORS')
        for code in errors:
            record = element(element(element(records,'ERROR'),'ERROR_MESSAGES'),'ERROR_MESSAGE')
            element(record,'ErrorMessageCategoryCode','ProcessingErrors')
            element(record,'ErrorMessageCode',code)
            element(record,'ErrorMessageText','Synthetic mock error; see local code reference')
    record = element(element(service,'STATUSES'),'STATUS')
    element(record,'StatusCode',status); element(record,'StatusName','Processing')
    if echo is not None:
        copied = deepcopy(echo)
        about = copied.find(qname('ABOUT_VERSIONS'))
        if about is not None: copied.remove(about)
        about = etree.Element(qname('ABOUT_VERSIONS')); copied.insert(0,about)
        element(element(about,'ABOUT_VERSION'),'DataVersionName','LPA_REQUEST')
        deals.append(copied)
    if status == 'Partial':
        node = sets
        for tag in ('DEAL_SET_SERVICES','DEAL_SET_SERVICE','EXTENSION','OTHER',
                    'lpa:DEAL_SET_SERVICE_EXTENSION','lpa:DEAL_SET_SERVICE_DETAIL'):
            node = element(node,tag)
        element(node,'lpa:AsynchronousIdentifier',async_id)
        element(node,'lpa:PollingIntervalValue',interval)
    return etree.tostring(root,encoding='UTF-8',xml_declaration=True)


class MockFMService:
    def __init__(self, toolkit, identity, clock, scenario='happy', intervals=(15,30)):
        if scenario not in SCENARIOS: raise LPAError('Unknown mock scenario')
        if not intervals or any(not isinstance(n,(int,float)) or not math.isfinite(n) or n<=0 for n in intervals):
            raise LPAError('Mock intervals must be finite and positive')
        self.toolkit,self.identity,self.clock = toolkit,identity,clock
        self.scenario,self.intervals = scenario,tuple(intervals)
        self.transactions,self.loans,self.calls = {},{},[]
        self.delivered_requests=[]  # Test observation only; never logged/exported automatically.

    def exchange(self, request):
        if request.path != ASSESSMENTS and not request.path.startswith(RESULTS):
            return Response(404,b'')
        if '://' in request.path or '?' in request.path or '#' in request.path:
            raise LPAError('Mock transport accepts only documented relative resource paths')
        self.calls.append({'method':request.method, 'operation':'submit' if request.path==ASSESSMENTS else 'retrieve', 'at':self.clock.now()})
        if self.scenario=='unauthorized' or not self.identity.accepts(request.headers,self.clock.now()):
            return Response(401,b'')
        if request.method=='POST' and request.path==ASSESSMENTS:
            return self._submit(request.body)
        if request.method=='GET' and request.path.startswith(RESULTS) and not request.body:
            return self._retrieve(unquote(request.path[len(RESULTS):]))
        return Response(404,b'')

    def _error(self, http, code):
        return Response(http,response_xml('Error',errors=[code]))

    def _submit(self, body):
        self.delivered_requests.append(body)
        report = self.toolkit.validate(body)
        if report['schema']['status']!='pass': return self._error(400,'PLP0014')
        if report['business']['status']!='pass': return self._error(400,'MOCK_BUSINESS_VALIDATION')
        if self.scenario=='http_400': return self._error(400,'MOCK_BUSINESS_VALIDATION')
        root = secure_parse(body)
        deals = root.xpath('//mismo:DEAL',namespaces=NS)
        if len(deals)!=1: return self._error(400,'MOCK_SINGLE_LOAN_ONLY')
        ids = root.xpath('//mismo:LOAN[@LoanRoleType="SubjectLoan"]/mismo:LOAN_IDENTIFIERS/mismo:LOAN_IDENTIFIER[mismo:LoanIdentifierType="Other" and mismo:LoanIdentifierTypeOtherDescription="LoanProductAdvisor"]/mismo:LoanIdentifier/text()',namespaces=NS)
        aus_ids = root.xpath('//mismo:LOAN[@LoanRoleType="SubjectLoan"]/mismo:UNDERWRITING/mismo:AUTOMATED_UNDERWRITINGS/mismo:AUTOMATED_UNDERWRITING/mismo:AutomatedUnderwritingCaseIdentifier/text()',namespaces=NS)
        if len(ids)>1 or len(aus_ids)>1: return self._error(400,'PLP0160')
        if ids or aus_ids:
            matches = [v for v in self.loans.values() if (not ids or ids[0]==v['lpa_loan_identifier']) and (not aus_ids or aus_ids[0]==v['aus_case_identifier'])]
            if len(matches)!=1: return self._error(400,'PLP0160')
            identifiers=matches[0]
        else:
            n=len(self.loans)+1
            # Request UID 433 permits eight characters on resubmission.
            identifiers={'lpa_loan_identifier':f'MOCK-LOAN-{n:06}', 'aus_case_identifier':f'MA{n:06}'}
            self.loans[identifiers['lpa_loan_identifier']]=identifiers
        async_id=f'MOCK-TX-{len(self.transactions)+1:06}'
        transaction={'identifiers':identifiers,'index':0,'echo':deals[0],'due':self.clock.now()+self.intervals[0]}
        self.transactions[async_id]=transaction
        if self.scenario=='timeout_submit': raise TransportFailure('Synthetic delivery failure after server acceptance')
        return Response(200,response_xml('Partial',identifiers,async_id,self.intervals[0],echo=deals[0]))

    def _retrieve(self, async_id):
        if async_id not in self.transactions: return self._error(400,'PLP0008')
        transaction=self.transactions[async_id]
        if self.clock.now()<transaction['due']: return self._error(400,'PLP0002')
        if self.scenario=='timeout_get': raise TransportFailure('Synthetic retrieval interruption')
        if self.scenario=='rate_limit': return Response(429,b'')
        if self.scenario=='server_error': return Response(500,b'')
        if self.scenario=='malformed': return Response(200,b'<broken')
        if self.scenario=='processing_error': return self._error(200,'PLP0010')
        transaction['index']+=1
        ids=deepcopy(transaction['identifiers'])
        if self.scenario=='identifier_conflict': ids['lpa_loan_identifier']='MOCK-CONFLICT'
        if transaction['index']<len(self.intervals) or self.scenario=='partial_forever':
            interval=self.intervals[min(transaction['index'],len(self.intervals)-1)]
            transaction['due']=self.clock.now()+interval
            return Response(200,response_xml('Partial',ids,async_id,interval,echo=transaction['echo']))
        return Response(200,response_xml('Completed',ids,echo=transaction['echo']))
