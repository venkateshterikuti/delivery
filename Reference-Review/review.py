"""Prepare private KB candidates from local source files. Never modify the release."""
import argparse
import hashlib
import json
from pathlib import Path
import xml.etree.ElementTree as ET


HERE = Path(__file__).resolve().parent
VENDORS = 'credit-vendors.json'
ERRORS = 'errors.json'
FIELDS = 'response-fields.json'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), 'Duplicate JSON key')
    return obj


def reject_constant(_):
    raise ValueError('Invalid numeric constant')


def decode(data):
    return json.loads(data.decode('utf-8-sig'), object_pairs_hook=unique, parse_constant=reject_constant)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def fingerprint(obj):
    return sha(json.dumps(obj, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode())


def string(value):
    return isinstance(value, str) and bool(value.strip()) and value == value.strip()


def index(obj, group, key, required):
    result = {}
    rows = obj[group]
    require(isinstance(rows, list) and rows, f'Missing or empty {group}')
    for row in rows:
        require(isinstance(row, dict) and all(string(row[k]) for k in (key, *required)),
                f'Expected nonempty strings in {group}')
        require(row[key] not in result, f'Duplicate {key} in {group}')
        result[row[key]] = row
    return result


def normalize_vendors(doc, profile):
    require(isinstance(doc.get('limitations'), list) and string(doc['null_meaning']),
            'Missing vendor limitations or null policy')
    companies = index(doc, 'credit_reporting_companies', 'lpa_code', ['name'])
    affiliates = index(doc, 'technical_affiliates', 'ta_code', ['name'])
    for row in companies.values():
        for short, long in [('lqa_code', 'loan_quality_advisor_code'),
                            ('lsa_code', 'loan_selling_advisor_code')]:
            require(short in row or long in row, 'Missing company product column')
            if long in row:
                require(row.setdefault(short, row[long]) == row[long], 'Conflicting product aliases')
            require(row[short] is None or string(row[short]), 'Product codes must be strings or null')
    mapping = profile['position_to_company']
    keys = set(mapping.values())
    require(keys <= companies.keys() and len(mapping) == len(keys) and keys != mapping.keys(),
            'Ambiguous or unsupported column mapping')
    layouts = set()
    for row in affiliates.values():
        table = row['codes_by_crc']
        require(isinstance(table, dict), 'Invalid company table')
        positions = table.keys() == mapping.keys()
        require(positions or table.keys() == keys, 'Unrecognized primary column layout')
        layouts.add(positions)
        if positions:
            row['codes_by_crc'] = {mapping[p]: v for p, v in table.items()}
        require(all(v is None or string(v) for v in table.values()), 'Code must be text or null')
        if 'secondary_codes_by_crc' in row:
            # No product or key inference for unverified secondary columns.
            require('unverified_secondary_columns' not in row, 'Conflicting secondary evidence')
            row['unverified_secondary_columns'] = row.pop('secondary_codes_by_crc')
        row['effective_dates_reviewed'] = False
    require(len(layouts) == 1, 'Mixed column layouts')
    doc['status'] = 'historical_reference_requires_review'
    doc['operational_validity'] = 'not_established'
    return {
        'company_products': {k: [r['lqa_code'], r['lsa_code']] for k, r in companies.items()},
        'affiliate_codes': {k: r['codes_by_crc'] for k, r in affiliates.items()},
        'company_names': {k: r['name'] for k, r in companies.items()},
        'affiliate_names': {k: r['name'] for k, r in affiliates.items()},
    }


def errors(doc):
    checks = {}
    for group, fields in [('processing_error_codes', ['summary']),
                          ('http_status_codes', ['description', 'component_summary'])]:
        rows = index(doc, group, 'code', fields)
        checks[group] = sorted(rows)
    require(set(checks['processing_error_codes']).isdisjoint(checks['http_status_codes']),
            'Ambiguous error code')
    return checks


def response_fields(doc, profile, extension):
    require(doc.get('release') == profile['release'] and
            doc.get('reference_type') == 'response_field_inventory', 'Wrong response inventory')
    fields = index(doc, 'fields', 'id', ['name', 'path', 'parent', 'cardinality', 'business_context'])
    for row in fields.values():
        source = row['source']
        require(string(source['sheet']) and (source.get('row') is None or type(source['row']) is int)
                and row['interpretation_status'] in ('metadata_only', 'implemented_structural', 'review_required'),
                'Invalid response metadata')
    if extension is None:
        return 0
    require(sha(extension) == profile['extension_sha256'], 'Unexpected response extension revision')
    # Parse only the pinned local bytes. Never resolve includes or imports.
    root = ET.fromstring(extension)
    parent = fields[profile['service_detail_id']]
    prefix, name = parent['name'].split(':')
    require(name == 'DEAL_SET_SERVICE_DETAIL' and parent['path'].endswith('/' + parent['name']),
            'Unrecognized service detail path')
    ns = {'x': 'http://www.w3.org/2001/XMLSchema'}
    children = root.findall(f"x:complexType[@name='{name}']/x:sequence/x:element", ns)
    require(children, 'No service detail children')
    for elem in children:
        local = elem.attrib['name']
        child = prefix + ':' + local
        field_id = parent['id'] + '.' + local
        require(field_id not in fields and all((f['path'], f['name']) != (parent['path'], child)
                                             for f in fields.values()), 'Overlapping response metadata')
        doc['fields'].append({
            'id': field_id, 'name': child, 'parent': parent['name'], 'path': parent['path'],
            'cardinality': elem.get('minOccurs', '1') + ':' + elem.get('maxOccurs', '1'),
            'business_context': parent['business_context'], 'interpretation_status': 'review_required',
            'source': {'sheet': parent['source']['sheet'], 'row': None, 'source_status': 'xsd_only',
                       'extension_sha256': sha(extension), 'type': elem.get('type')},
        })
    return len(children)


def merge_evidence(documents, baseline, profile):
    """Keep incoming descriptions and comments. Place alternate text in a separate review field."""
    evidence = {}
    for name, groups in ((ERRORS, [('processing_error_codes', 'code'), ('http_status_codes', 'code')]),
                         (VENDORS, [('credit_reporting_companies', 'lpa_code'),
                                    ('technical_affiliates', 'ta_code')])):
        raw = (baseline / name).read_bytes()
        require(sha(raw) == profile['baseline_sha256'][name], f'Baseline mismatch in {name}')
        original = decode(raw)
        target = documents[name]
        require('baseline_evidence' not in target, 'Supply original unmerged inputs')
        target['baseline_evidence'] = {k: v for k, v in original.items() if k not in dict(groups)}
        differences = {}
        for group, key in groups:
            lookup = index(original, group, key, [])
            differing = []
            for row in target[group]:
                require('baseline_evidence' not in row, 'Overlapping baseline evidence')
                prior = lookup[row[key]]
                extra = {k: v for k, v in prior.items() if k not in row or row[k] != v}
                if extra:
                    row['baseline_evidence'] = extra
                if any(k in row and row[k] != v for k, v in extra.items()):
                    differing.append(row[key])
            differences[group] = differing
        evidence[name] = {'sha256': sha(raw), 'rows_with_different_values': differences}
    return evidence


def prepare(kb, profile, extension=None, baseline=None):
    documents, inputs = {}, {}
    for name in (ERRORS, VENDORS, FIELDS):
        path = kb / name
        if name == FIELDS and not path.exists():
            continue
        raw = path.read_bytes()
        doc = decode(raw)
        require(doc['reference_format'] == 1 and isinstance(doc['source'], dict) and doc['source'],
                'Missing source or unknown format')
        inputs[name] = sha(raw)
        documents[name] = doc
    checks = normalize_vendors(documents[VENDORS], profile)
    checks.update(errors(documents[ERRORS]))
    mismatches = [key for key, value in checks.items() if fingerprint(value) != profile['checks'][key]]
    require(not mismatches, 'Reviewed data differ in ' + ', '.join(mismatches) + '. Request source review.')
    require(extension is None or FIELDS in documents, 'Extension requires response-fields.json')
    added = response_fields(documents[FIELDS], profile, extension) if FIELDS in documents else 0
    merged = merge_evidence(documents, baseline, profile) if baseline else {}
    return documents, {
        'baseline_comparison': merged,
        'status': 'candidate_requires_review', 'approved': False, 'submission_ready': False,
        'input_sha256': inputs, 'policy_fingerprint': fingerprint(profile),
        'matched_groups': {key: len(value) for key, value in checks.items()},
        'unverified_secondary_tables': sum('unverified_secondary_columns' in row
                                          for row in documents[VENDORS]['technical_affiliates']),
        'added_response_metadata': added, 'polling_unit': None,
        'unverified': ['Error text and comments', 'Secondary product columns', 'Vendor effective dates',
                       'Response workbook interpretation', 'Polling units and limits', 'Release acceptance'],
    }


def save(out, docs, report):
    payloads = {}
    for name, doc in docs.items():
        payloads[name] = (json.dumps(doc, ensure_ascii=False, indent=2) + '\n').encode()
    report['candidate_sha256'] = {name: sha(data) for name, data in payloads.items()}
    out.mkdir(mode=0o700)
    for name, data in payloads.items():
        with (out / name).open('xb') as stream:
            stream.write(data)
    with (out / 'review.json').open('x', encoding='utf-8', newline='\n') as stream:
        json.dump(report, stream, indent=2)
        stream.write('\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kb', type=Path, required=True, help='Source directory containing the JSON files')
    parser.add_argument('--baseline', type=Path, help='Optional approved directory with original reviewed references')
    parser.add_argument('--extension', type=Path, help='Optional local response extension XSD')
    parser.add_argument('--out', type=Path, required=True, help='Unused private directory outside the release')
    args = parser.parse_args()
    try:
        kb, out = args.kb.resolve(), args.out.resolve()
        require(not out.exists() and not out.is_relative_to(kb) and not out.is_relative_to(HERE.parent),
                'Choose a fresh directory outside the source and release')
        if args.baseline:
            require(not out.is_relative_to(args.baseline.resolve()), 'Choose output outside the baseline')
        profile = decode((HERE / 'review-profile.json').read_bytes())
        documents, report = prepare(kb, profile, args.extension.read_bytes() if args.extension else None, args.baseline)
        save(out, documents, report)
        print('Private candidates written. Custodian review required. See review.json.')
    except (OSError, ValueError, KeyError, AttributeError, TypeError, ET.ParseError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
