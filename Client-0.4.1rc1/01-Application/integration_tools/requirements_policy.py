"""Reviewed request policies for the pinned 6.1.00 workbook.

UIDs refer to the request workbook, not globally unique XML element names.
Expressions are data interpreted by requirements.py; source prose is never eval'd.
"""
CATALOG_ID = '20e6c443c9637dc17e866b2fefcb983c7a7e5a438a846988958d769f77bf0fa8'
POLICY_VERSION = '6.1.00-2'
SUBJECT_LIEN = ('194', 'FirstLien')
RELATIONSHIP_LIMIT = 300  # Request workbook, 10-xlink RELATIONSHIPs, row 8


def eq(uid, *values): return ('eq', str(uid), list(values))
def ne(uid, *values): return ('ne', str(uid), list(values))
def has(uid): return ('present', str(uid))
def every(*items): return ('all', *items)
def either(*items): return ('any', *items)
def fact(name): return ('fact', name)
def number(uid, op, value): return ('number', str(uid), op, str(value))

CONV, FHA, VA = eq('197', 'Conventional'), eq('197', 'FHA'), eq('197', 'VA')
GOV = eq('197', 'FHA', 'VA')
REFI, PURCHASE = eq('195', 'Refinance'), eq('195', 'Purchase')
ARM = eq('114', 'AdjustableRate')
REO = eq('8', 'RealEstateOwned')
RETAINED = every(REO, eq('16', 'Retain'))
UNDERWRITING = ne('428', 'Prequalification')
CURRENT_JOB, PREVIOUS_JOB = eq('303', 'Current'), eq('457', 'Previous')
SELF_EMPLOYED = every(CURRENT_JOB, eq('297', 'true'))
CREDIT, VERIFICATION, DOCUMENTS = eq('431.1', 'Credit'), eq('431.4', 'Verification'), eq('431.2', 'DocumentPreparation')
EDUCATION = every(CONV, eq('249', 'true'), eq('251', 'Education'))
MERGED = every(CREDIT, eq('431.5', 'Merge'))
ASSET_ACCOUNTS = ('Bond', 'BridgeLoanNotDeposited', 'CertificateOfDepositTimeDeposit', 'CheckingAccount',
                  'IndividualDevelopmentAccount', 'LifeInsurance', 'MoneyMarketFund', 'MutualFund',
                  'RetirementFund', 'SavingsAccount', 'Stock', 'StockOptions', 'TrustAccount')

PRESENCE = {}
SEVERITY = {}

def set_policy(uids, expression, severity='error'):
    for uid in uids.split():
        if uid in PRESENCE: raise ValueError('Duplicate policy UID: ' + uid)
        PRESENCE[uid] = expression
        SEVERITY[uid] = severity

# A field in a repeating object must be checked within that particular object.
set_policy('5 8 81 82 85 86 89 90 91 93 95 185 185.5 186 256 257 258', True)
set_policy('6', eq('8', *ASSET_ACCOUNTS), 'warning')
set_policy('7', every(has('8'), ne('8', 'RealEstateOwned')))
set_policy('9', eq('8', 'Other'))
set_policy('10', eq('8', 'GiftOfCash', 'GiftOfPropertyEquity', 'Grant'))
set_policy('11', eq('10', 'Other'))
# Either grant component may be absent; their combined presence and sum are checked separately.
set_policy('12.5 12.6', False)
set_policy('12', eq('8', 'GiftOfCash', 'Grant'))
set_policy('13', every(eq('8', *ASSET_ACCOUNTS), fact('asset_holder_available')))
set_policy('16', REO)
set_policy('17', ('linked_reo_expenses',))
set_policy('18 19', every(RETAINED, fact('rental_income_available')))
set_policy('20', every(REO, REFI))
set_policy('21 24 25.5 25 26', every(REO, fact('owned_property_address_available')))
set_policy('23', every(REO, fact('separate_address_unit')))
set_policy('28', every(RETAINED, fact('owned_property_is_condo_or_coop')))
set_policy('32 33.5', RETAINED)
set_policy('33', every(RETAINED, fact('owned_property_value_available')))
set_policy('33.7', every(CONV, REO, eq('20', 'true'), fact('accessory_units_exist')))
set_policy('37 40 156', UNDERWRITING)
set_policy('39', every(UNDERWRITING, fact('separate_address_unit')))
set_policy('42 43', either(GOV, UNDERWRITING))
set_policy('44', eq('178', 'IncomeBasedDeedRestrictionsTerminate', 'IncomeBasedDeedRestrictionsSurvive'))
set_policy('46', eq('55', 'Manufactured'), 'warning')
set_policy('48.5', every(eq('66', 'true'), eq('50', 'Condominium')), 'warning')
set_policy('50', every(eq('58', '1'), eq('66', 'true')))
set_policy('50.1', every(eq('50', 'Condominium'), fact('condo_project_id_available')))
set_policy('52 55', every(eq('58', '1'), ('not_condominium',)))
set_policy('56', every(GOV, eq('160', 'true')))
set_policy('57', FHA)
set_policy('62', fact('collateral_warranty_relief_requested'))
set_policy('63', every(UNDERWRITING, ('absent', '74')))
set_policy('67', fact('mixed_usage_information_available'))
set_policy('70', every(PURCHASE, FHA, fact('gross_rental_income_available')))
set_policy('71', every(PURCHASE, either(eq('69', 'Investment'), number('58', 'gt', 1)), fact('net_rental_income_available')))
set_policy('71.7', every(CONV, fact('accessory_units_exist')))
set_policy('72', every(CONV, fact('appraisal_identifier_available')))
set_policy('74', every(UNDERWRITING, ('absent', '63')))
set_policy('75', fact('property_data_identifier_available'))
set_policy('80', PURCHASE)
set_policy('80.5', every(PURCHASE, fact('sales_or_excess_financing_concessions')))
set_policy('83', fact('expense_has_more_than_ten_payments'))
set_policy('84', eq('83', 'Other'))
set_policy('87', every(eq('93', 'HELOC'), fact('heloc_limit_available')))
set_policy('124', fact('liability_account_available'))
set_policy('90.5', eq('93', 'MortgageLoan'), 'warning')
set_policy('94', eq('93', 'Other'))
set_policy('97', every(REFI, eq('93', 'MortgageLoan', 'HELOC')))
set_policy('98', every(has('93'), fact('liability_holder_available')))
set_policy('202 205', ('related_loan',))
set_policy('102 103 104 105 107 108 113 163 189', ARM)
set_policy('102.1', eq('102', 'Other'))
set_policy('117.1 119 121 122.5', eq('159', 'true'))
set_policy('123.1', eq('123.2', 'LenderCredit'))
set_policy('123.2', fact('lender_paid_closing_costs'))
set_policy('125', every(eq('160', 'true'), fact('construction_costs_available')))
set_policy('126', eq('160', 'true'))
set_policy('127', eq('126', 'ConstructionToPermanent'))
set_policy('129', every(eq('160', 'true'), fact('original_land_cost_available')))
set_policy('130', either(eq('160', 'true'), eq('178', 'CHOICERenoEXpress', 'CHOICERenoEXpressDTSArea',
    'CHOICERenovation', 'CHOICERenovationInProgress', 'GreenCHOICE')))
set_policy('137', either(GOV, every(CONV, fact('financed_mi_available'))))
set_policy('137.1', fact('total_mi_fee_available'))
set_policy('137.2', fact('prepaid_estimate_available'))
set_policy('137.3', every(REFI, fact('refinance_debts_amount_available')))
set_policy('142', fact('seller_credits_available'))
set_policy('478', every(FHA, either(fact('originator_fha_approved'), fact('sponsored_originator_ein_unavailable'))))
set_policy('479', every(FHA, fact('two_lenders_in_transaction')))
set_policy('147.5', every(REFI, FHA, fact('fha_mip_refund_available')))
set_policy('148', every(REFI, GOV, either(fact('last_submission_before_closing'), fact('government_refinance_type_available'))))
set_policy('149', eq('148', 'Other'))
set_policy('150 245', VA)
set_policy('203 204', every(('related_loan',), eq('205', 'true')))
set_policy('153.5', eq('153', 'Other'))
set_policy('161 191', REFI)
set_policy('162', every(eq('178', 'GreenCHOICE'), fact('energy_improvements_information_available')))
set_policy('206 183 209', every(('related_loan',), eq('205', 'false')))
set_policy('165', ARM, 'warning')
set_policy('167', eq('162', 'true'))
set_policy('172', has('173'))
set_policy('424', has('425'))
set_policy('174', has('175'))
set_policy('170.5', has('171.5'))  # Identifier-type-specific scopes.
set_policy('173', either(every(FHA, fact('last_submission_before_closing')), every(VA, fact('agency_case_available'))))
set_policy('425', fact('previously_submitted'))
set_policy('425.5', eq('425', 'Other'))
set_policy('175', fact('mers_registered'))
set_policy('171.5', fact('universal_loan_identifier_available'))
set_policy('469', fact('discount_points_available'))
set_policy('176', fact('unrepresented_loan_feature'))
set_policy('177', every(REFI, fact('refinance_program_applies')))
set_policy('178', fact('loan_program_applies'))
set_policy('428', False)  # Documented default derived without modifying input XML.
set_policy('179 180', eq('157', 'true'))
set_policy('183.1', every(('related_loan',), eq('183', 'Other')))
set_policy('207', ('related_loan',))
set_policy('207.1', every(('related_loan',), eq('206', 'true')))
set_policy('187.5', eq('185.5', 'Other'))
set_policy('187', eq('186', 'Other'))
set_policy('188', fact('projected_reserves_available'))
set_policy('188.5', every(CONV, fact('residual_income_available')))
set_policy('189.5', either(FHA, every(CONV, fact('positive_rental_history_provision'))), 'warning')
set_policy('190', every(REFI, eq('191', 'CashOut')))
set_policy('433', has('424'))
set_policy('210 211', True)  # Each existing alias has its own required name.
set_policy('212', fact('alias_middle_name_exists'))
set_policy('213', fact('alias_suffix_exists'))
set_policy('225', fact('middle_name_exists'))
set_policy('226', fact('suffix_exists'))
set_policy('227', fact('mailing_address_differs'))
set_policy('230', every(has('227'), fact('separate_address_unit')))
set_policy('231 232', has('227'))
set_policy('233 234', every(has('227'), eq('232', 'US', 'CA')))
set_policy('472', every(CONV, fact('scif_language_selected')))
set_policy('473', every(CONV, either(eq('472', 'zxx'), fact('scif_other_language_written'))))
set_policy('474', every(CONV, either(fact('scif_language_selected'), fact('scif_language_refused'))))
set_policy('235', ('multiple_borrowers',))
set_policy('236', eq('262', 'true'))
set_policy('239', either(VA, fact('dependent_count_available')))
set_policy('246', every(VA, fact('spousal_va_eligibility_available')))
set_policy('247 385', every(EDUCATION, ('multiple_education_events',)))
set_policy('248', EDUCATION)
set_policy('249', every(CONV, fact('homeownership_education_required')))
set_policy('251', every(CONV, eq('249', 'true')))
set_policy('255', eq('257', 'true'))
set_policy('259', eq('258', 'Other'))
set_policy('267', every(FHA, eq('268', 'Yes'), eq('269', 'Yes')))
set_policy('268', eq('269', 'Yes'))
set_policy('270', fact('judgment_information_available'))
set_policy('272', GOV)
set_policy('277', eq('268', 'Yes'))
set_policy('279', eq('280', 'true'))
set_policy('284', PURCHASE)
set_policy('264', has('265'))
set_policy('265', fact('credit_extenuating_or_inaccurate_information'))
set_policy('266', eq('265', 'Other'))
set_policy('286', every(CURRENT_JOB, eq('297', 'false')))
set_policy('288.1', every(CURRENT_JOB, fact('additional_employer_name_exists')))
set_policy('290 297 298 302 304 306', CURRENT_JOB)
set_policy('300 305', SELF_EMPLOYED)
set_policy('303', True)
set_policy('445.3', every(PREVIOUS_JOB, fact('additional_employer_name_exists')))
set_policy('445 452 453 454 456', PREVIOUS_JOB)
set_policy('457', fact('previous_employment_required'))
for uid in '308 309 310 311 312 313 314.5 314 315 319 317 307'.split():
    # Availability of one answer never means every demographic answer exists.
    set_policy(uid, every(CONV, fact('field_'+uid+'_supplied')))
set_policy('316', every(CONV, either(eq('315', 'Other'), fact('hmda_other_ethnicity_supplied'))))
set_policy('319.1', every(CONV, either(eq('319', 'OtherAsian'), fact('hmda_other_asian_supplied'))))
set_policy('319.2', every(CONV, either(eq('319', 'OtherPacificIslander'), fact('hmda_other_pacific_supplied'))))
set_policy('318', every(CONV, either(eq('317', 'AmericanIndianOrAlaskaNative'), fact('hmda_additional_race_supplied'))))
set_policy('324', every(VA, eq('325', 'ActiveDuty'), fact('military_completion_date_available')))
set_policy('325', every(VA, eq('245', 'true'), eq('246', 'false')))
set_policy('328 460', fact('separate_address_unit'))
set_policy('458 461 462 466 467', True)  # Existing prior-residence scope.
set_policy('463 464', eq('462', 'US', 'CA'))
set_policy('468', number('335', 'lt', 24))
set_policy('384', CONV)
set_policy('387', EDUCATION)
set_policy('434', True)
set_policy('435', every(CREDIT, fact('credit_ordering_lender_has_branch')))
set_policy('359', every(FHA, ('not', fact('originator_fha_approved'))))
set_policy('485', FHA)
set_policy('486', every(FHA, has('485')))
set_policy('344', fact('creditor_is_individual'))
set_policy('345', ('not', fact('creditor_is_individual')))
set_policy('567', True)
set_policy('347', ('has_related_loan',))
set_policy('569', fact('vesting_information_available'))
set_policy('571', eq('569', 'Other'))
set_policy('570', fact('property_owner_information_available'))
set_policy('572', True)
set_policy('573', fact('property_in_trust'))
set_policy('488.1 431.7 431.5', CREDIT)
# UID 253 condition contradicts its ForceNew note: enforce Reissue, preserve the ForceNew alternatives.
set_policy('253', every(MERGED, eq('431.7', 'Reissue')))
set_policy('489', MERGED)
set_policy('568', every(CREDIT, either(eq('431.5', 'Merge'), has('253'))))
set_policy('431.1', fact('merged_credit_or_infile_repull_requested'))
set_policy('488.4 492 493', every(CONV, VERIFICATION))
set_policy('431.4', every(CONV, fact('verification_report_requested')))
set_policy('490.2', DOCUMENTS)
set_policy('490.1', every(DOCUMENTS, ne('490.2', 'MetadataResponse')))
set_policy('490.3', every(DOCUMENTS, eq('490.2', 'MergedCredit', 'MetadataResponse')))
set_policy('431.2', fact('additional_document_formats_requested'))

# Duplicate XML paths need explicit semantic scopes, never document-wide name matching.
IDENTIFIERS = {'170':'LenderLoan', '171':'LenderLoan', '172':'AgencyCase', '173':'AgencyCase',
 '424':'Other', '425':'Other', '425.5':'Other', '174':'MERS_MIN', '175':'MERS_MIN',
 '170.5':'UniversalLoan', '171.5':'UniversalLoan'}
ROLE_UIDS = {'384':'HousingCounselingAgency','385.1':'HousingCounselingAgency','385':'HousingCounselingAgency',
 '386':'HousingCounselingAgency','387':'HousingCounselingAgency','434':'LenderBranch','435':'LenderBranch',
 '359':'LoanOriginationCompany','485':'LoanOriginationCompany','486':'LoanOriginationCompany',
 '344':'NotePayTo','345':'NotePayTo','567.5':'NotePayTo','567':'NotePayTo','347':'NotePayTo',
 '569':'PropertyOwner','571':'PropertyOwner','570':'PropertyOwner','572':'Trust','573':'Trust'}
RELATIONSHIPS = {
 'ASSET_IsAssociatedWith_ROLE': ('397 398 399 396', 12),
 'ASSET_IsAssociatedWith_LIABILITY': ('409 410 411 408', 14),
 'EXPENSE_IsAssociatedWith_ROLE': ('405 406 407 404', 16),
 'LIABILITY_IsAssociatedWith_ROLE': ('403.2 403.3 403.4 403.1', 18),
 'LOAN_IsAssociatedWith_ROLE': ('421 422 423 420', 20),
 'COUNSELING_EVENT_IsAssociatedWith_ROLE': ('417 418 419 416', 22),
 'CURRENT_INCOME_ITEM_IsAssociatedWith_EMPLOYER': ('393 394 395 392', 24),
 'ROLE_IsAssociatedWith_SERVICE': ('446.1 447.1 448.1 445.1', 26),
}
REL_UIDS = {uid: arc for arc, (uids, _) in RELATIONSHIPS.items() for uid in uids.split()}

# Evaluate collection-triggering fields at an ancestor even when no collection exists.
# Validation inside each existing instance is still performed separately.
COLLECTION_TRIGGERS = {
 '123.2': ('LOAN', fact('lender_paid_closing_costs')),
 '249': ('BORROWER', every(CONV, fact('homeownership_education_required'))),
 '258': ('BORROWER', fact('non_self_employment_income_exists')),
 '303': ('BORROWER', fact('current_employment_exists')),
 '457': ('BORROWER', fact('previous_employment_required')),
 '325': ('BORROWER', every(VA, eq('245','true'), eq('246','false'))),
 '265': ('BORROWER', fact('credit_extenuating_or_inaccurate_information')),
 '210': ('PARTY', fact('aliases_exist')),
}
for uid in '308 309 310 311 312 313 314.5 314 315 319 317 307'.split():
    COLLECTION_TRIGGERS[uid] = ('BORROWER', PRESENCE[uid])

# These facts cannot be inferred from XML alone. True means the cited condition
# has actually been checked against the client record / referenced eligibility rules.
ATTESTATIONS = {
 '190': 'cash_out_calculation_reviewed',
 '248': 'education_within_twelve_months_of_closing',
 '297': 'current_self_employment_classification_reviewed',
 '457': 'employment_history_covers_required_two_years',
 '472': 'language_answer_supplied_by_borrower',
 '473': 'language_answer_supplied_by_borrower',
 '474': 'language_answer_supplied_by_borrower',
 '568': 'credit_vendor_pair_and_effective_date_reviewed',
}
# Known source conflicts are recorded individually in generated coverage.
SOURCE_NOTES = {
 '10':'Condition names GiftOfPropertyEquity; relationship table uses GiftOfEquity. Use the native XSD value and review this discrepancy.',
 '12.5':'Workbook XPath names ulad:ASSET_DETAIL_EXTENSION but the native schema places this field in lpa:ASSET_DETAIL_EXTENSION.',
 '12.6':'Same native-schema path correction as UID 12.5; either grant component is allowed, with an exact decimal sum check.',
 '17':'Resolve the mortgage relationship per owned property. When the linked liability flag is absent, UID 90.5 documents a false default.',
 '201.5':'The conditionality cell marks the loan SequenceNumber required although its note says best practice; enforce the required classification.',
 '428':'The default-address note lists UID 39 (unit) although units are conditional. Omitted status with address data requires a reviewed completeness fact; an explicit status avoids inference.',
 '253':'ForceNew may omit an identifier according to note 1; Reissue requires it. Submit forbids it.',
 '393':'Relationship table row 25 prints an asset arcrole for income/employer endpoints; main-field arcrole and endpoint definitions take precedence.',
 '394':'Same relationship-table conflict as UID 393; validate both endpoint types and borrower ownership.',
 '395':'Same relationship-table conflict as UID 393; validate both endpoint types and borrower ownership.',
}
