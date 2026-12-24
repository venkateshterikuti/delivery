"""Deterministic, scoped validation of the complete reviewed request catalog.

The compiler reads structured source cells only. Conditional logic is authored in
requirements_policy; natural-language requirements are never interpreted at runtime.
"""
import re
import hashlib
from collections import Counter
from datetime import date
from decimal import Decimal, InvalidOperation
from lxml import etree

from .catalog import check_catalog
from .common import LPAError, digest
from . import requirements_policy as policy

NS = {'mismo':'http://www.mismo.org/residential/2009/schemas',
      'request':'http://www.freddiemac.com/lpa/LPALoanAssessmentService/schemas',
      'lpa':'http://www.datamodelextension.org/Schema/LPA',
      'ulad':'http://www.datamodelextension.org/Schema/ULAD',
      'xlink':'http://www.w3.org/1999/xlink'}
ARC = 'urn:fdc:mismo.org:2009:residential/'
PREFIX = '/request:LPALoanAssessmentServiceRequest/'


def qualified(name):
    return name if ':' in name else 'mismo:' + name


def active_text(cell):
    if cell.get('font', {}).get('strike'): return ''
    if cell.get('runs'):
        return ''.join(r['text'] for r in cell['runs'] if not (r.get('font') or {}).get('strike')).strip()
    return cell.get('text', '').strip()


def normalized_parts(path):
    # Workbook predicates describe business context; they are not executable XPath.
    if '/COUNSELING[' in path:
        path = path.split('/COUNSELING[')[0] + '/COUNSELING/COUNSELING_EVENTS/' + path.split('/COUNSELING_EVENTS/')[-1]
    path = re.sub(r'\[[^]]*\]', '', path)
    return [part for part in path.split('/') if part]


def selectors(field):
    uid, context = field['uid'], field['context']
    parts = normalized_parts(field['xpath'])
    if uid in ('12.5', '12.6'):
        parts = ['lpa:ASSET_DETAIL_EXTENSION' if p == 'ulad:ASSET_DETAIL_EXTENSION' else p for p in parts]
    xpath = [qualified(p) for p in parts]
    if 'LOAN' in parts:
        i = parts.index('LOAN')
        if uid not in ('101', '201.5', '194'):
            related = 'RELATED' in context or uid in ('202','203','204','205','206','207','207.1','183','183.1','209')
            xpath[i] += "[@LoanRoleType='" + ('RelatedLoan' if related else 'SubjectLoan') + "']"
    if 'PARTY' in parts and 'DEAL' in parts:
        i = parts.index('PARTY')
        role = policy.ROLE_UIDS.get(uid, 'Borrower')
        xpath[i] += "[mismo:ROLES/mismo:ROLE/mismo:ROLE_DETAIL/mismo:PartyRoleType='" + role + "']"
        if 'ROLE' in parts:
            i = parts.index('ROLE')
            xpath[i] += "[mismo:ROLE_DETAIL/mismo:PartyRoleType='" + role + "']"
    if uid in policy.IDENTIFIERS:
        xpath[parts.index('LOAN_IDENTIFIER')] += "[mismo:LoanIdentifierType='" + policy.IDENTIFIERS[uid] + "']"
    if 'EMPLOYER' in parts:
        status = 'Previous' if 'PREV' in context else 'Current'
        xpath[parts.index('EMPLOYER')] += "[mismo:EMPLOYMENT/mismo:EmploymentStatusType='" + status + "']"
    if 'RESIDENCE' in parts:
        status = 'Prior' if 'PRIOR' in context else 'Current'
        xpath[parts.index('RESIDENCE')] += "[mismo:RESIDENCE_DETAIL/mismo:BorrowerResidencyType='" + status + "']"
    if 'COUNSELING_EVENT' in parts:
        kind = 'Counseling' if uid in ('494','495','496','497','498','499','500') else 'Education'
        xpath[parts.index('COUNSELING_EVENT')] += "[mismo:COUNSELING_EVENT_DETAIL/mismo:CounselingType='" + kind + "']"
    if 'HOUSING_EXPENSE' in parts:
        kind = 'Present' if 'BORROWER' in parts else 'Proposed'
        xpath[parts.index('HOUSING_EXPENSE')] += "[mismo:HousingExpenseTimingType='" + kind + "']"
    if 'SERVICE' in parts:
        kind = {'LPA-SERVICE-AUS':'AutomatedUnderwritingSystem','LPA-SERVICE-Credit':'Credit',
                'LPA-SERVICE-Verif':'Verification','LPA-SERVICE-Doc Prep':'DocumentPreparation'}[context]
        xpath[parts.index('SERVICE')] += "[mismo:EXTENSION/mismo:OTHER/lpa:SERVICE_EXTENSION/lpa:SERVICE_DETAIL/lpa:ServiceType='" + kind + "']"
    if uid in policy.REL_UIDS:
        xpath[parts.index('RELATIONSHIP')] += "[@xlink:arcrole='" + ARC + policy.REL_UIDS[uid] + "']"
    parent = PREFIX + '/'.join(xpath)
    term = ('@' + field['term']) if field['kind'] == 'attribute' else qualified(field['term'])
    repeats = {'ASSET','EXPENSE','LIABILITY','LOAN','PARTY','ROLE','BORROWER','ALIAS','EMPLOYER',
               'CURRENT_INCOME_ITEM','HOUSING_EXPENSE','RESIDENCE','COUNSELING_EVENT','PURCHASE_CREDIT',
               'CLOSING_ADJUSTMENT_ITEM','DECLARATION_EXPLANATION','HMDA_RACE','HMDA_RACE_DESIGNATION',
               'HMDA_ETHNICITY_ORIGIN','MILITARY_SERVICE','SERVICE','REQUESTED_DOCUMENT','RELATIONSHIP','DEAL'}
    indices = [i for i,p in enumerate(parts) if p in repeats]
    index = max(indices) if indices else 0
    # Presence of these objects is itself a requirement, so anchor above them.
    if uid in policy.IDENTIFIERS: index = parts.index('LOAN')
    if uid in ('431','431.1','431.4','431.2','387','435','359','347','570','573'): index = parts.index('DEAL')
    if uid in ('326','329','331','332','334','335','336','468'): index = parts.index('BORROWER')
    if uid in ('436','437'): index = parts.index('DEAL_SETS')
    return {'parent':parent, 'select':parent+'/'+term, 'scope':PREFIX+'/'.join(xpath[:index+1]),
            'parts':parts, 'segments':xpath, 'scope_depth':index+1}


def enum_values(field, rows):
    cell = rows[field['source']['row']]['cells'].get('I', {})
    text = active_text(cell)
    if field['term'].startswith('xlink:'): return None
    if field['uid'] == '568': return None  # Composite CRC/affiliate values are not a single-digit enum.
    if not text: return None
    if text.startswith('See Tab '): return None  # Resolved from the active supported-enumeration table below.
    return [value.strip() for value in text.split('|') if value.strip()]


def compile_requirements(catalog):
    check_catalog(catalog)
    if catalog['catalog_id'] != policy.CATALOG_ID:
        raise LPAError('Request policies require review for this catalog identity; do not repin without review')
    from .reconciliation import interpretations
    alternatives = interpretations(catalog)
    rows = {r['row']:r for r in catalog['source_rows']}
    enums = {}
    for row in catalog['reference_tables']['8-Supported Enums']:
        cells = row['cells']
        uid_text = active_text(cells.get('A', {}))
        if not re.fullmatch(r'[\d. |]+', uid_text): continue
        values = [v.strip() for v in re.split(r'[\n|]', active_text(cells.get('C', {}))) if v.strip()]
        for uid in uid_text.split('|'):
            key = format(Decimal(uid.strip()).normalize(), 'f')
            enums.setdefault(key, []).extend(values)
    fields = []
    for field in catalog['fields']:
        uid = field['uid']
        if field["key"] in alternatives:
            attribute, value, _ = alternatives[field["key"]]
            field = {**field, attribute:value}
        spec = {**selectors(field), 'uid':uid, 'field_key':field['key'], 'term':field['term'],
                'source':field['source'], 'format':field['format'], 'severity':policy.SEVERITY.get(uid,'error')}
        if uid in policy.PRESENCE: expression = policy.PRESENCE[uid]
        elif field['conditionality'] == 'R': expression = True
        elif field['term'] == 'SequenceNumber' and field['conditionality'] != 'N/A':
            expression = True
            spec['severity'] = 'warning'  # Mandatory for xlink containers checked independently.
        elif uid in policy.REL_UIDS: expression = True
        elif field['conditionality'] in ('O','N/A'): expression = False
        else: raise LPAError('Unreviewed conditional field UID: '+uid)
        spec['presence'] = expression
        if uid in policy.COLLECTION_TRIGGERS:
            ancestor, trigger = policy.COLLECTION_TRIGGERS[uid]
            depth = spec['parts'].index(ancestor) + 1
            spec['collection_trigger'] = {'scope': PREFIX + '/'.join(spec['segments'][:depth]),
                                          'scope_depth': depth, 'presence': trigger}
        spec['unused'] = field['conditionality'] == 'N/A'
        spec['prohibited'] = uid in ('33.6','71.6')
        spec['enums'] = enum_values(field, rows)
        if field['enumerations'].startswith('See Tab '):
            spec['enums'] = sorted(set(enums.get(uid, [])))
            if not spec['enums']: raise LPAError('Supported enumerations unresolved for UID '+uid)
        if uid == '102':
            spec['enums'] = sorted(set((spec['enums'] or []) + ['LIBOR','MonthlyFiveYearTreasurySecuritiesConstantMaturityFRBH15',
                'MonthlyOneYearTreasurySecuritiesConstantMaturityFRBH15','MonthlyThreeYearTreasurySecuritiesConstantMaturityFRBH15']))
        # Four source format cells are blank; the native schema supplies their primitive type.
        if not spec['format']:
            spec['format'] = 'schema_only' if uid == '237.5' else 'Boolean'
            spec['format_basis'] = 'native_schema; source format cell blank'
        if '[' in field['xpath']:
            spec['path_basis'] = 'native_schema_path_with_explicit_context; source uses descriptive/malformed predicates'
        if uid in policy.SOURCE_NOTES: spec['source_note'] = policy.SOURCE_NOTES[uid]
        etree.XPath(spec['select'], namespaces=NS)
        etree.XPath(spec['scope'], namespaces=NS)
        fields.append(spec)
    containers = []
    for row in catalog['source_rows']:
        cells=row['cells']; cardinality=active_text(cells.get('E',{})); path=active_text(cells.get('C',{}))
        if not re.fullmatch(r'\d+:\d+',cardinality) or not path.startswith('MESSAGE'): continue
        # Scalar cardinality is handled at its field; only container rows have no term.
        if active_text(cells.get('F',{})): continue
        parts=normalized_parts(path)
        if any(not re.fullmatch(r'(?:\w+:)?[A-Z][A-Z_0-9]*',p) for p in parts):
            raise LPAError('Unresolved container path at workbook row '+str(row['row']))
        if parts[-1]=='ulad:ASSET_DETAIL_EXTENSION' and active_text(cells.get('D',{}))=='lpa:ASSET_DETAIL_EXTENSION':
            parts[-1]='lpa:ASSET_DETAIL_EXTENSION'
        minimum,maximum=map(int,cardinality.split(':'))
        sample=next((f for f in catalog['fields'] if f['source']['row']>row['row']
                     and normalized_parts(f['xpath'])[:len(parts)]==normalized_parts(path)),None)
        segments=selectors(sample)['segments'][:len(parts)] if sample else list(map(qualified,parts))
        # The first identifier row limits the whole collection; following rows limit individual types.
        if row['row']==297: segments[-1]='mismo:LOAN_IDENTIFIER'
        # Workbook row 759's minimum is conditional on borrower/liability linkage;
        # the relationship coverage check enforces it when those objects exist.
        if row['row']==759: minimum=0
        containers.append({'id':'container-'+str(row['row']), 'parent':PREFIX+'/'.join(segments[:-1]) if len(parts)>1 else PREFIX[:-1],
            'child':segments[-1], 'min':minimum, 'max':maximum, 'source':{'sheet':'7-LPA XML Req File Data Reqts','row':row['row']}})
    return {'policy_version':policy.POLICY_VERSION, 'catalog_id':catalog['catalog_id'], 'fields':fields, 'containers':containers}


def lexical_issue(value, spec):
    """Check supplied lexical value, preserving leading zeros and exact decimal arithmetic."""
    if not value.strip(): return 'empty_value'
    if spec['enums'] is not None and value.strip() not in spec['enums']: return 'unsupported_business_enum'
    fmt=' '.join(spec['format'].split())
    match=re.fullmatch(r'String (\d+)',fmt)
    if match and len(value)>int(match[1]): return 'string_length_exceeded'
    value=value.strip()
    match=re.fullmatch(r'Numeric (\d+)',fmt)
    if match and not re.fullmatch(r'[0-9]{1,'+match[1]+'}',value): return 'invalid_integer_format'
    match=re.fullmatch(r'(Amount|Percent) (\d+)\.(\d+)',fmt)
    if match and not re.fullmatch(r'-?[0-9]{1,'+match[2]+r'}(?:\.[0-9]{1,'+match[3]+'})?',value): return 'invalid_decimal_format'
    if fmt=='Boolean' and value not in ('true','false'): return 'invalid_business_boolean'
    if fmt=='Date YYYY-MM-DD':
        try:
            if not re.fullmatch(r'\d{4}-\d{2}-\d{2}',value): return 'invalid_date_format'
            date.fromisoformat(value)
        except ValueError: return 'invalid_date_format'
    if spec['uid']=='253' and not re.fullmatch(r'[A-Za-z0-9]+',value): return 'credit_identifier_not_alphanumeric'
    if spec['uid']=='72' and not re.fullmatch(r'[0-9A-H]+',value): return 'invalid_appraisal_identifier'
    if spec['uid']=='568' and not re.fullmatch(r'(?:[124589]|[12345789][0-9]{3})',value): return 'invalid_crc_affiliate_shape'
    return None


def canonical_path(node):
    reverse={uri:prefix for prefix,uri in NS.items()}
    pieces=[]
    for item in reversed([node,*node.iterancestors()]):
        q=etree.QName(item); name=reverse.get(q.namespace,'unknown')+':'+q.localname
        parent=item.getparent()
        same=[n for n in parent if n.tag==item.tag] if parent is not None else [item]
        pieces.append(name+'['+str(same.index(item)+1)+']')
    return '/'+ '/'.join(pieces)


class Evaluation:
    def __init__(self, root, contract, context=None):
        self.root,self.contract=root,contract
        self.by_uid={f['uid']:f for f in contract['fields']}
        self.selected={f['uid']:root.xpath(f['select'],namespaces=NS) for f in contract['fields']}
        self.context=context if context is not None else {'context_format':1,'facts':[]}
        if (not isinstance(self.context,dict) or self.context.get('context_format')!=1
                or not isinstance(self.context.get('facts'),list)):
            raise LPAError('Unsupported requirement context')
        if self.context.get('mode', 'standard') != 'standard':
            raise LPAError('This reviewed policy supports standard LPA requests; counselor-specific policies require separate review')
        if self.context.get('request_sha256') and self.context['request_sha256'] != request_fingerprint(root):
            raise LPAError('Requirement context belongs to a different XML request; review the facts again')
        self.facts={}
        for item in self.context['facts']:
            if (not isinstance(item,dict) or set(item)!={'name','scope','value','basis'} or
                type(item['value']) is not bool or not isinstance(item['basis'],str) or not item['basis'].strip() or
                not isinstance(item['name'],str) or not isinstance(item['scope'],str)):
                raise LPAError('Context facts require name, scope, boolean value and a reviewed basis')
            key=(item['name'],item['scope'])
            if key in self.facts: raise LPAError('Duplicate context fact')
            if not re.fullmatch(r'[a-z0-9_.]+',item['name']): raise LPAError('Invalid context fact name')
            if not re.fullmatch(r'(?:/(?:request|mismo|lpa|ulad):[A-Za-z_][A-Za-z_0-9]*\[[1-9][0-9]*\])+',item['scope']):
                raise LPAError('Context scope must be a canonical, indexed XML element path')
            if len(root.xpath(item['scope'],namespaces=NS))!=1:
                raise LPAError('Context scope does not identify an existing XML element; regenerate the review template')
            self.facts[key]=item['value']
        self.missing=set()

    def linked(self, nodes, scope, spec, target):
        common=0
        for a,b in zip(spec['parts'],target['parts']):
            if a!=b: break
            common+=1
        # References to another party role or loan role belong to the shared
        # collection, never to the current borrower/related-loan instance.
        for i,(a,b) in enumerate(zip(spec['segments'],target['segments'])):
            if a!=b and spec['parts'][i] in ('PARTY','LOAN'):
                common=min(common,i)
                break
        # Common path is anchored to the current XML entity, even for duplicate terms.
        depth=min(common,spec['scope_depth'])
        ancestors=list(reversed([scope,*scope.iterancestors()]))
        anchor=ancestors[depth] if depth<len(ancestors) else scope
        return [n for n in nodes if (n.getparent() if isinstance(n,etree._ElementUnicodeResult) else n) is anchor
                or anchor in (n.getparent() if isinstance(n,etree._ElementUnicodeResult) else n).iterancestors()]

    def values(self, uid, scope, spec):
        target=self.by_uid[uid]
        nodes=self.linked(self.selected[uid],scope,spec,target)
        values=[str(n) if isinstance(n,etree._ElementUnicodeResult) else (n.text or '') for n in nodes]
        values=[v.strip() for v in values if v.strip()]
        if uid=='428' and not values:
            # UID 428 explicitly defines the default; no mutation of the input.
            address=all(self.values(u,scope,spec) for u in ('37','40','42','43'))
            if not address:return ['Prequalification']
            if self.values('39',scope,spec):return ['Underwriting']
            key=('subject_address_complete_for_status_default',canonical_path(scope))
            if key not in self.facts:
                self.missing.add(key)
                return []
            return ['Underwriting' if self.facts[key] else 'Prequalification']
        return values

    def condition(self, expr, scope, spec):
        if isinstance(expr,bool): return expr
        op,*args=expr
        if op in ('all','any'):
            before=set(self.missing); values=[]
            for arg in args:
                value=self.condition(arg,scope,spec); values.append(value)
                if (op=='all' and value is False) or (op=='any' and value is True):
                    self.missing=before
                    return value
            result=None if None in values else (op=='all')
            if result is not None: self.missing=before
            return result
        if op=='not':
            value=self.condition(args[0],scope,spec); return None if value is None else not value
        if op=='fact':
            key=(args[0],canonical_path(scope))
            if key not in self.facts:
                self.missing.add(key)
                return None
            return self.facts[key]
        if op in ('present','absent','eq','ne','number'):
            values=self.values(args[0],scope,spec)
            if op=='present': return bool(values)
            if op=='absent': return not values
            if not values: return None if args[0]=='428' else False
            if op=='eq': return any(v in args[1] for v in values)
            if op=='ne': return all(v not in args[1] for v in values)
            try:
                comparisons={'lt':lambda a,b:a<b,'gt':lambda a,b:a>b,'ge':lambda a,b:a>=b,'le':lambda a,b:a<=b}
                return any(comparisons[args[1]](Decimal(v),Decimal(args[2])) for v in values)
            except (InvalidOperation,KeyError): return None
        deal=next((a for a in [scope,*scope.iterancestors()] if a.tag=='{'+NS['mismo']+'}DEAL'),None)
        if deal is None: return None
        if op=='related_loan':
            loan=next((a for a in [scope,*scope.iterancestors()] if a.tag=='{'+NS['mismo']+'}LOAN'),None)
            return loan is not None and loan.get('LoanRoleType')=='RelatedLoan'
        if op=='has_related_loan': return bool(deal.xpath("mismo:LOANS/mismo:LOAN[@LoanRoleType='RelatedLoan']",namespaces=NS))
        if op=='multiple_borrowers': return len(deal.xpath("mismo:PARTIES/mismo:PARTY/mismo:ROLES/mismo:ROLE[mismo:ROLE_DETAIL/mismo:PartyRoleType='Borrower']",namespaces=NS))>1
        if op=='multiple_education_events': return len(deal.xpath('.//mismo:COUNSELING_EVENT',namespaces=NS))>1
        if op=='not_condominium': return 'Condominium' not in self.values('50',scope,spec)
        if op=='linked_reo_expenses':
            if not self.condition(policy.RETAINED,scope,spec): return False
            label=scope.get('{'+NS['xlink']+'}label')
            targets=deal.xpath("mismo:RELATIONSHIPS/mismo:RELATIONSHIP[@xlink:arcrole=$arc and @xlink:from=$label]/@xlink:to",namespaces=NS,arc=ARC+'ASSET_IsAssociatedWith_LIABILITY',label=label or '')
            liabilities=deal.xpath('mismo:LIABILITIES/mismo:LIABILITY',namespaces=NS)
            matches=[n for n in liabilities if n.get('{'+NS['xlink']+'}label') in targets]
            if not matches: return True
            return any(n.findtext('mismo:LIABILITY_DETAIL/mismo:LiabilityPaymentIncludesTaxesInsuranceIndicator',default='false',namespaces=NS)=='false' for n in matches)
        raise LPAError('Unknown reviewed requirement operation: '+op)


def evaluate_requirements(root,catalog,context=None,contract=None):
    contract=contract or compile_requirements(catalog)
    env=Evaluation(root,contract,context)
    results=[]
    for spec in contract['fields']:
        issues=[]; scopes=root.xpath(spec['scope'],namespaces=NS)
        for node in env.selected[spec['uid']]:
            value=str(node) if isinstance(node,etree._ElementUnicodeResult) else (node.text or '')
            error=lexical_issue(value,spec)
            parent=node.getparent() if isinstance(node,etree._ElementUnicodeResult) else node
            if error: issues.append({'code':error,'path':canonical_path(parent),'severity':'error'})
            if spec['prohibited']: issues.append({'code':'field_prohibited','path':canonical_path(parent),'severity':'error'})
            elif spec['unused']: issues.append({'code':'field_not_used','path':canonical_path(parent),'severity':'warning'})
        for scope in scopes:
            values=env.values(spec['uid'],scope,spec)
            # Deriving UID 428's default must not count it as a supplied field.
            if spec['uid']=='428' and not values:
                issues.append({'code':'default_requires_review','path':canonical_path(scope),'severity':'review'})
                continue
            if values: continue
            accumulated=set(env.missing); env.missing=set()
            required=env.condition(spec['presence'],scope,spec)
            if required is True and not values:
                issues.append({'code':'required_field_missing','path':canonical_path(scope),'severity':spec['severity']})
            elif required is None and not values:
                issues.append({'code':'condition_requires_review','path':canonical_path(scope),'severity':'review',
                               'facts':[{'name':n,'scope':p} for n,p in sorted(env.missing)]})
            env.missing |= accumulated
        trigger=spec.get('collection_trigger')
        if trigger:
            outer={**spec,'scope_depth':trigger['scope_depth']}
            for scope in root.xpath(trigger['scope'],namespaces=NS):
                if env.values(spec['uid'],scope,outer): continue
                accumulated=set(env.missing); env.missing=set()
                required=env.condition(trigger['presence'],scope,outer)
                if required is True:
                    issues.append({'code':'required_collection_missing','path':canonical_path(scope),'severity':'error'})
                elif required is None:
                    issues.append({'code':'collection_condition_requires_review','path':canonical_path(scope),'severity':'review',
                                   'facts':[{'name':n,'scope':p} for n,p in sorted(env.missing)]})
                env.missing |= accumulated
        status='fail' if any(i['severity']=='error' for i in issues) else 'review_required' if any(i['severity']=='review' for i in issues) else 'pass' if scopes or env.selected[spec['uid']] else 'not_applicable'
        results.append({'id':'field-'+spec['uid'],'uid':spec['uid'],'field_key':spec['field_key'],
                        'source':spec['source'],'status':status,'evaluated':len(scopes),'issues':issues})
    seen=set()
    for rule in contract['containers']:
        identity=(rule['parent'],rule['child'])
        if identity in seen: continue
        seen.add(identity); issues=[]
        for parent in root.xpath(rule['parent'],namespaces=NS):
            count=len(parent.xpath(rule['child'],namespaces=NS))
            if not rule['min']<=count<=rule['max']:
                issues.append({'code':'container_cardinality','path':canonical_path(parent),'severity':'error',
                               'min':rule['min'],'max':rule['max'],'observed':count})
        results.append({'id':rule['id'],'source':rule['source'],'status':'fail' if issues else 'pass','issues':issues})
    # Relationship and cross-field checks are a separate set, preserving all failures.
    from .requirements_checks import cross_checks
    results.extend(cross_checks(root,env))
    return {'policy_version':policy.POLICY_VERSION,'field_count':len(contract['fields']),
            'status':'fail' if any(r['status']=='fail' for r in results) else 'review_required' if env.missing or any(r['status']=='review_required' for r in results) else 'pass',
            'results':results,'context_sha256':digest(context) if context else None,
            'unresolved_facts':[{'name':n,'scope':p} for n,p in sorted(env.missing)],
            'submission_ready':False}


def request_fingerprint(root):
    """Bind optional saved review contexts to the exact parsed request content."""
    return hashlib.sha256(etree.tostring(root,method='c14n')).hexdigest()


def context_template(root,catalog,context=None):
    report=evaluate_requirements(root,catalog,context)
    facts=list((context or {}).get('facts',[]))
    facts.extend({**item,'value':None,'basis':''} for item in report['unresolved_facts'])
    return {'context_format':1,'mode':'standard','request_sha256':request_fingerprint(root),'facts':facts}
