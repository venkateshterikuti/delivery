"""Lookup recorded credit-vendor facts without inventing combinations or effective dates."""
from .common import LPAError


def query_vendors(reference, search):
    if reference.get('reference_format') != 1 or not search.strip():
        raise LPAError('Supply a supported vendor reference and nonempty query')
    needle = search.strip().casefold()
    results = []
    for group in ('credit_reporting_companies', 'technical_affiliates'):
        for row in reference[group]:
            codes = ([row.get(k) for k in ('lpa_code','lqa_code','lsa_code')] if group == 'credit_reporting_companies'
                     else [row['ta_code'], *row['codes_by_crc'].values()])
            if needle in row['name'].casefold() or needle in codes:
                results.append({'kind': group, **row})
    return {'vendor_report_format': 1, 'status': 'reference_only', 'source': reference['source'],
            'matches': results, 'operational_validity': 'not_established',
            'null_meaning': reference['null_meaning'], 'limitations': reference['limitations'],
            'combination_policy': 'Only explicitly recorded codes are returned; no concatenation or effective-date inference.'}
