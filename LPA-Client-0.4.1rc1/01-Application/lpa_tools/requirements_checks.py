"""Reviewed multi-field, collection and relationship requirements."""
from decimal import Decimal, InvalidOperation
from lxml import etree
from .requirements import NS, ARC, canonical_path
from .applicants import MAX_BORROWERS
from . import requirements_policy as policy


def cross_checks(root, env):
    results=[]
    def check(name,node,ok,source,severity='error'):
        results.append({'id':name,'source':source,'status':'pass' if ok else 'review_required' if severity=='review' else 'fail',
                        'issues':[] if ok else [{'code':name,'path':canonical_path(node),'severity':severity}]})
    def nodes(node,path): return node.xpath(path,namespaces=NS)
    def values(node,path): return [(n.text or '').strip() for n in nodes(node,path)]
    def value(node,path,default=''):
        found=values(node,path);return found[0] if len(found)==1 else default
    def numeric(node,path):
        val=value(node,path)
        try:
            result=Decimal(val) if val else None
            return result if result is not None and result.is_finite() else None
        except InvalidOperation:return None
    def field_source(*uids): return {'uids':list(uids),'sheet':'7-LPA XML Req File Data Reqts'}
    def reviewed(name,node,spec,source):
        result=env.condition(('fact',name),node,spec)
        check(name,node,result is True,source,'review' if result is None else 'error')

    # Even supplied values sometimes require evidence unavailable from XML.
    for uid,name in policy.ATTESTATIONS.items():
        spec=env.by_uid[uid]
        for scope in nodes(root,spec['scope']):
            if env.values(uid,scope,spec): reviewed(name,scope,spec,field_source(uid))
    label='{'+NS['xlink']+'}label'
    for deal in nodes(root,'.//mismo:DEAL'):
        subject=nodes(deal,"mismo:LOANS/mismo:LOAN[@LoanRoleType='SubjectLoan']")
        check('one_subject_loan',deal,len(subject)==1,field_source('101'))
        borrowers=nodes(deal,"mismo:PARTIES/mismo:PARTY/mismo:ROLES/mismo:ROLE[mismo:ROLE_DETAIL/mismo:PartyRoleType='Borrower']")
        check('borrower_present',deal,bool(borrowers),field_source('337'))
        check('borrower_limit',deal,len(borrowers)<=MAX_BORROWERS,field_source('337'))
        if not subject: continue
        loan=subject[0]
        mortgage=value(loan,'mismo:TERMS_OF_LOAN/mismo:MortgageType')
        purpose=value(loan,'mismo:TERMS_OF_LOAN/mismo:LoanPurposeType')
        if purpose=='Refinance':
            free=env.condition(('fact','refinance_property_previously_free_and_clear'),loan,env.by_uid['191'])
            check('refinance_free_and_clear_reviewed',loan,free is not None,field_source('191'),'review')
            if free is True:
                check('free_and_clear_refinance_cash_out',loan,
                      value(loan,'mismo:REFINANCE/mismo:RefinanceCashOutDeterminationType')=='CashOut',field_source('191'))
        related=nodes(deal,"mismo:LOANS/mismo:LOAN[@LoanRoleType='RelatedLoan']")
        check('subject_first_lien',loan,value(loan,'mismo:TERMS_OF_LOAN/mismo:LienPriorityType')==policy.SUBJECT_LIEN[1],field_source(policy.SUBJECT_LIEN[0]))
        for other in related:
            check('related_not_first_lien',other,value(other,'mismo:TERMS_OF_LOAN/mismo:LienPriorityType') not in ('','FirstLien'),field_source('194'))
            payment=numeric(other,'mismo:PAYMENT/mismo:PAYMENT_RULE/mismo:InitialPrincipalAndInterestPaymentAmount')
            if payment is not None: check('related_payment_nonnegative',other,payment>=0,field_source('207'))
        assets=nodes(deal,'mismo:ASSETS/mismo:ASSET'); liabilities=nodes(deal,'mismo:LIABILITIES/mismo:LIABILITY')
        expenses=nodes(deal,'mismo:EXPENSES/mismo:EXPENSE'); services=nodes(deal,'mismo:SERVICES/mismo:SERVICE')
        events=nodes(deal,'.//mismo:COUNSELING_EVENT'); incomes=nodes(deal,'.//mismo:CURRENT_INCOME_ITEM'); employers=nodes(deal,'.//mismo:EMPLOYER')
        def asset_type(n):return value(n,'mismo:ASSET_DETAIL/mismo:AssetType')
        def liability_type(n):return value(n,'mismo:LIABILITY_DETAIL/mismo:LiabilityType')
        def service_type(n):return value(n,'mismo:EXTENSION/mismo:OTHER/lpa:SERVICE_EXTENSION/lpa:SERVICE_DETAIL/lpa:ServiceType')
        eligible_assets=[n for n in assets if asset_type(n) not in ('RealEstateOwned','GiftOfCash','GiftOfPropertyEquity','GiftOfEquity','Grant')]
        reo=[n for n in assets if asset_type(n)=='RealEstateOwned']
        mortgages=[n for n in liabilities if liability_type(n) in ('MortgageLoan','HELOC')]
        roles=nodes(deal,'mismo:PARTIES/mismo:PARTY/mismo:ROLES/mismo:ROLE')
        role_type=lambda n:value(n,'mismo:ROLE_DETAIL/mismo:PartyRoleType')
        for role in roles:
            check('supported_party_role',role,role_type(role) in {'Borrower',*policy.ROLE_UIDS.values()},field_source('337'),'review')
        for service in services:
            check('supported_service_type',service,service_type(service) in
                  ('AutomatedUnderwritingSystem','Credit','Verification','DocumentPreparation'),field_source('431','431.1','431.4','431.2'),'review')
        note_roles=[n for n in roles if role_type(n)=='NotePayTo']
        agencies=[n for n in roles if role_type(n)=='HousingCounselingAgency']
        education=[n for n in events if value(n,'mismo:COUNSELING_EVENT_DETAIL/mismo:CounselingType')=='Education' and value(n,'mismo:COUNSELING_EVENT_DETAIL/mismo:CounselingConfirmationIndicator')=='true']
        job_income=[n for n in incomes if value(n,'mismo:CURRENT_INCOME_ITEM_DETAIL/mismo:EmploymentIncomeIndicator')=='true']
        current_jobs=[n for n in employers if value(n,'mismo:EMPLOYMENT/mismo:EmploymentStatusType')=='Current' and value(n,'mismo:EMPLOYMENT/mismo:EmploymentBorrowerSelfEmployedIndicator')=='false']
        linked_services=[n for n in services if service_type(n) in ('Credit','Verification')]
        contracts={
            'ASSET_IsAssociatedWith_ROLE':(eligible_assets,borrowers,eligible_assets if len(borrowers)>1 else [],[],12),
            'ASSET_IsAssociatedWith_LIABILITY':(reo,mortgages,[],[n for n in mortgages if value(n,'mismo:LIABILITY_DETAIL/mismo:LiabilityExclusionIndicator')=='false'],14),
            'EXPENSE_IsAssociatedWith_ROLE':(expenses,borrowers,expenses if len(borrowers)>1 else [],[],16),
            'LIABILITY_IsAssociatedWith_ROLE':(liabilities,borrowers,liabilities if len(borrowers)>1 else [],[],18),
            'LOAN_IsAssociatedWith_ROLE':(related,note_roles,related,[],20),
            'COUNSELING_EVENT_IsAssociatedWith_ROLE':(education,agencies,education if mortgage=='Conventional' and len(events)>1 else [],[],22),
            'CURRENT_INCOME_ITEM_IsAssociatedWith_EMPLOYER':(job_income,current_jobs,job_income,current_jobs,24),
            'ROLE_IsAssociatedWith_SERVICE':(borrowers,linked_services,[],linked_services if len(borrowers)>1 else [],26),
        }
        labels={}
        for n in deal.iter():
            if n.get(label):labels.setdefault(n.get(label),[]).append(n)
        for text,entities in labels.items():
            check('unique_deal_xlink_label',entities[0],len(entities)==1,{'sheet':'10-xlink RELATIONSHIPs','row':3})
        relations=nodes(deal,'mismo:RELATIONSHIPS/mismo:RELATIONSHIP')
        check('relationship_total_limit',deal,len(relations)<=policy.RELATIONSHIP_LIMIT,{'sheet':'10-xlink RELATIONSHIPs','row':8})
        resolved={k:[] for k in contracts}
        for relation in relations:
            arc=relation.get('{'+NS['xlink']+'}arcrole','')
            key=arc.removeprefix(ARC)
            check('supported_relationship_arcrole',relation,arc.startswith(ARC) and key in contracts,{'sheet':'10-xlink RELATIONSHIPs','row':10})
            if key not in contracts:continue
            sources,targets,_,_,row=contracts[key]
            a=labels.get(relation.get('{'+NS['xlink']+'}from'),[])
            b=labels.get(relation.get('{'+NS['xlink']+'}to'),[])
            ok=len(a)==len(b)==1 and a[0] in sources and b[0] in targets
            check('relationship_endpoint_types',relation,ok,{'sheet':'10-xlink RELATIONSHIPs','row':row})
            if not ok:continue
            check("distinct_relationship", relation, (a[0], b[0]) not in resolved[key],
                  {"sheet": "10-xlink RELATIONSHIPs", "row": row})
            if key=='CURRENT_INCOME_ITEM_IsAssociatedWith_EMPLOYER':
                owner=lambda n:next((a for a in n.iterancestors() if a.tag=='{'+NS['mismo']+'}BORROWER'),None)
                same=owner(a[0]) is owner(b[0])
                check('income_employer_same_borrower',relation,same,field_source('393','394','395'))
                if not same:continue
            resolved[key].append((a[0],b[0]))
        for key,(sources,targets,needed_from,needed_to,row) in contracts.items():
            for n in needed_from:check('required_link_'+key,n,any(a is n for a,b in resolved[key]),{'sheet':'10-xlink RELATIONSHIPs','row':row})
            for n in needed_to:check('required_target_link_'+key,n,any(b is n for a,b in resolved[key]),{'sheet':'10-xlink RELATIONSHIPs','row':row})
        for asset in assets:
            detail=nodes(asset,'mismo:ASSET_DETAIL')
            if not detail:continue
            detail=detail[0]
            source=value(detail,'mismo:FundsSourceType'); other=value(detail,'mismo:FundsSourceTypeOtherDescription')
            if mortgage=='Conventional' and asset_type(asset)=='Grant' and (source=='Lender' or other=='NonOriginatingLender'):
                prefix='mismo:EXTENSION/mismo:OTHER/lpa:ASSET_DETAIL_EXTENSION/'
                closing=numeric(detail,prefix+'lpa:GiftGrantClosingCostAmount')
                down=numeric(detail,prefix+'lpa:GiftGrantDownPaymentAmount')
                total=numeric(detail,'mismo:AssetCashOrMarketValueAmount')
                check('grant_component_required',asset,closing is not None or down is not None,field_source('12.5','12.6'))
                check('grant_components_equal_asset_value',asset,total is not None and (closing or Decimal(0))+(down or Decimal(0))==total,field_source('12.5','12.6'))
            owned='mismo:OWNED_PROPERTY/mismo:OWNED_PROPERTY_DETAIL/'
            if purpose=='Refinance' and value(asset,owned+'mismo:OwnedPropertySubjectIndicator')=='true':
                check('refinanced_subject_retained',asset,
                      value(asset,owned+'mismo:OwnedPropertyDispositionStatusType')=='Retain',field_source('16','20'))
            gross=numeric(asset,owned+'mismo:OwnedPropertyRentalIncomeGrossAmount'); net=numeric(asset,owned+'mismo:OwnedPropertyRentalIncomeNetAmount')
            check('rental_gross_net_pair',asset,(gross is None)==(net is None),field_source('18','19'))
        for employer in employers:
            check('employment_status_required',employer,value(employer,'mismo:EMPLOYMENT/mismo:EmploymentStatusType') in ('Current','Previous'),field_source('303','457'))
            employment=value(employer,'mismo:EMPLOYMENT/mismo:EmploymentStatusType')
            own=value(employer,'mismo:EMPLOYMENT/mismo:OwnershipInterestType')
            self_employed=value(employer,'mismo:EMPLOYMENT/mismo:EmploymentBorrowerSelfEmployedIndicator')
            if employment=='Current' and own:
                check('self_employment_ownership_consistency',employer,
                      (own=='GreaterThanOrEqualTo25Percent')==(self_employed=='true'),field_source('297','305'))
            start=value(employer,'mismo:EMPLOYMENT/mismo:EmploymentStartDate')
            end=value(employer,'mismo:EMPLOYMENT/mismo:EmploymentEndDate')
            if start and end:
                check('employment_date_order',employer,start<=end,field_source('453','456'))
        for income in incomes:
            kind=value(income,'mismo:CURRENT_INCOME_ITEM_DETAIL/mismo:IncomeType')
            amount=numeric(income,'mismo:CURRENT_INCOME_ITEM_DETAIL/mismo:CurrentIncomeMonthlyTotalAmount')
            # Payment obligations, rather than received income, require external direction evidence.
            if kind in ('Alimony','SeparateMaintenance') and amount is not None:
                spec=env.by_uid['258']; obligation=env.condition(('fact','income_is_payment_obligation'),income,spec)
                check('income_obligation_direction_reviewed',income,obligation is not None,field_source('258'),'review')
                if obligation is True:check('income_obligation_negative',income,amount<0,field_source('258'))
            if kind in ('TipIncome','AccessoryUnitIincome'):
                reviewed('income_'+kind.lower()+'_eligibility_reviewed',income,env.by_uid['258'],field_source('258'))
            if kind=='AccessoryUnitIincome':
                check('adu_income_subject_conventional_primary',income,mortgage=='Conventional' and
                      value(deal,'mismo:COLLATERALS/mismo:COLLATERAL/mismo:SUBJECT_PROPERTY/mismo:PROPERTY_DETAIL/mismo:PropertyUsageType')=='PrimaryResidence',field_source('258'))
        for index in env.linked(env.selected['102'],loan,env.by_uid['102'],env.by_uid['102']):
            if index.text and index.text.strip()!='Other':
                reviewed('alternative_arm_index_eligible',loan,env.by_uid['102'],field_source('102'))
        for n in subject+related:
            identifiers=nodes(n,'mismo:LOAN_IDENTIFIERS/mismo:LOAN_IDENTIFIER')
            kinds=[value(i,'mismo:LoanIdentifierType') for i in identifiers]
            check('unique_loan_identifier_types',n,len(kinds)==len(set(kinds)),field_source('171','173','425','175','171.5'))
        for borrower in nodes(deal,'.//mismo:BORROWER'):
            residences=nodes(borrower,'mismo:RESIDENCES/mismo:RESIDENCE')
            current=[r for r in residences if value(r,'mismo:RESIDENCE_DETAIL/mismo:BorrowerResidencyType')=='Current']
            check('one_current_residence',borrower,len(current)==1,field_source('336'))
            for residence in residences:
                check('residence_type_required',residence,value(residence,'mismo:RESIDENCE_DETAIL/mismo:BorrowerResidencyType') in ('Current','Prior'),field_source('336','468'))
            for expense in nodes(borrower,'mismo:HOUSING_EXPENSES/mismo:HOUSING_EXPENSE'):
                check('borrower_housing_timing',expense,value(expense,'mismo:HousingExpenseTimingType')=='Present',field_source('322'))
            expenses_b=nodes(borrower,"mismo:HOUSING_EXPENSES/mismo:HOUSING_EXPENSE[mismo:HousingExpenseTimingType='Present']")
            if current:
                basis=value(current[0],'mismo:RESIDENCE_DETAIL/mismo:BorrowerResidencyBasisType')
                if basis in ('Rent','LivingRentFree'):
                    rent=[e for e in expenses_b if value(e,'mismo:HousingExpenseType')=='Rent']
                    amounts=[numeric(e,'mismo:HousingExpensePaymentAmount') for e in rent]
                    check('current_rent_amount',borrower,len(amounts)==1 and amounts[0] is not None and (amounts[0]>0 if basis=='Rent' else amounts[0]==0),field_source('323'))
                elif basis=='Own':
                    reviewed('all_current_housing_expenses_supplied',borrower,env.by_uid['323'],field_source('323'))
            race=nodes(borrower,'mismo:GOVERNMENT_MONITORING/mismo:HMDA_RACES/mismo:HMDA_RACE')
            count=sum(max(1,len(nodes(r,'mismo:HMDA_RACE_DESIGNATIONS/mismo:HMDA_RACE_DESIGNATION'))) for r in race)
            check('hmda_race_combination_limit',borrower,count<=5,field_source('317','319'))
            ethnicity=nodes(borrower,'.//ulad:HMDAEthnicityType')
            origins=nodes(borrower,'.//mismo:HMDAEthnicityOriginType')
            # Origins refine HispanicOrLatino rather than add a duplicate parent selection.
            count=sum((max(1,len(origins)) if (n.text or '').strip()=='HispanicOrLatino' else 1) for n in ethnicity)
            check('hmda_ethnicity_combination_limit',borrower,count<=5 and len(origins)<=5,field_source('307','315'))
            for path,limit,uids in [('mismo:GOVERNMENT_MONITORING/mismo:HMDA_RACES/mismo:HMDA_RACE',5,('317','319')),
                                     ('mismo:MILITARY_SERVICES/mismo:MILITARY_SERVICE',3,('325',))]:
                check('borrower_collection_limit_'+uids[0],borrower,len(nodes(borrower,path))<=limit,field_source(*uids))
        for event in events:
            check('counseling_type_required',event,value(event,'mismo:COUNSELING_EVENT_DETAIL/mismo:CounselingType') in ('Education','Counseling'),field_source('251','500'))
        for party in nodes(deal,"mismo:PARTIES/mismo:PARTY[mismo:ROLES/mismo:ROLE/mismo:ROLE_DETAIL/mismo:PartyRoleType='Borrower']"):
            refusal=value(party,'.//ulad:LanguageRefusalIndicator')
            language=value(party,'mismo:LANGUAGES/mismo:LANGUAGE/mismo:LanguageCode')
            if refusal=='true': check('language_refusal_has_no_selection',party,not language,field_source('472','474'))
        for service in services:
            typ=service_type(service)
            if typ=='Verification':check('verification_conventional_only',service,mortgage=='Conventional',field_source('431.4'))
            if typ=='Credit':
                prefix='mismo:CREDIT/mismo:CREDIT_REQUEST/mismo:CREDIT_REQUEST_DATAS/mismo:CREDIT_REQUEST_DATA/mismo:CREDIT_REQUEST_DATA_DETAIL/'
                action=value(service,prefix+'mismo:CreditReportRequestActionType')
                report_id=value(service,prefix+'mismo:CreditReportIdentifier')
                report_type=value(service,prefix+'mismo:CreditReportType')
                if action=='Submit':check('submit_omits_credit_report_identifier',service,not report_id,field_source('431.7'))
                if mortgage=='FHA':check('fha_merged_credit_required',service,report_type=='Merge',field_source('431.5'))
                if action=='ForceNew':
                    targets=[b for a,b in resolved['ROLE_IsAssociatedWith_SERVICE'] if b is service]
                    check('force_new_has_borrower_link',service,bool(targets),field_source('488.1'))
    return results
