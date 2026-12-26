"""Synthetic, offline tests for the standalone reference review helper."""
import json
from pathlib import Path
import tempfile
import unittest

import review as r


class ReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.kb, self.base = self.root / 'kb', self.root / 'base'
        self.kb.mkdir()
        self.base.mkdir()
        common = dict(reference_format=1, source={'document': 'synthetic'})
        self.vendors = dict(common, limitations=[], null_meaning='blank',
            credit_reporting_companies=[
                dict(name='One', lpa_code='8', loan_quality_advisor_code='080', loan_selling_advisor_code=None),
                dict(name='Two', lpa_code='9', loan_quality_advisor_code=None, loan_selling_advisor_code='090')],
            technical_affiliates=[dict(name='Test', ta_code='007', codes_by_crc={'1': '0001', '2': None},
                                       secondary_codes_by_crc={'1': None, '2': '0002'})])
        self.errors = dict(common, processing_error_codes=[dict(code='E1', summary='Local', comment='Keep')],
                           http_status_codes=[dict(code='403', description='Forbidden', component_summary='Demo')])
        self.profile = dict(position_to_company={'1': '8', '2': '9'}, release='synthetic',
                            service_detail_id='example', checks={})
        facts = dict(company_products={'8': ['080', None], '9': [None, '090']},
                     affiliate_codes={'007': {'8': '0001', '9': None}},
                     company_names={'8': 'One', '9': 'Two'}, affiliate_names={'007': 'Test'},
                     processing_error_codes=['E1'], http_status_codes=['403'])
        self.profile['checks'] = {k: r.fingerprint(v) for k, v in facts.items()}
        self.write()

    def write(self):
        for name, doc in [(r.VENDORS, self.vendors), (r.ERRORS, self.errors)]:
            (self.kb / name).write_text(json.dumps(doc))

    def test_preserve_and_normalize(self):
        raw = (self.kb / r.VENDORS).read_bytes()
        docs, report = r.prepare(self.kb, self.profile)
        row = docs[r.VENDORS]['technical_affiliates'][0]
        self.assertEqual(row['codes_by_crc'], {'8': '0001', '9': None})
        self.assertEqual(row['unverified_secondary_columns']['2'], '0002')
        self.assertFalse(row['effective_dates_reviewed'])
        self.assertFalse(report['approved'])
        self.assertEqual(docs[r.ERRORS]['processing_error_codes'][0]['comment'], 'Keep')
        self.assertEqual((self.kb / r.VENDORS).read_bytes(), raw)
        r.save(self.root / 'out', docs, report)
        with self.assertRaises(FileExistsError):
            r.save(self.root / 'out', docs, report)

    def test_baseline_merge(self):
        docs, _ = r.prepare(self.kb, self.profile)
        docs[r.ERRORS]['processing_error_codes'][0]['summary'] = 'Earlier'
        self.profile['baseline_sha256'] = {}
        for name, doc in docs.items():
            data = json.dumps(doc).encode()
            (self.base / name).write_bytes(data)
            self.profile['baseline_sha256'][name] = r.sha(data)
        merged, report = r.prepare(self.kb, self.profile, baseline=self.base)
        row = merged[r.ERRORS]['processing_error_codes'][0]
        self.assertEqual((row['summary'], row['baseline_evidence']['summary']), ('Local', 'Earlier'))
        self.assertEqual(report['baseline_comparison'][r.ERRORS]['rows_with_different_values']
                         ['processing_error_codes'], ['E1'])
        (self.base / r.ERRORS).write_text('{}')
        with self.assertRaisesRegex(ValueError, 'Baseline mismatch'):
            r.prepare(self.kb, self.profile, baseline=self.base)

    def test_alias_conflict(self):
        self.vendors['credit_reporting_companies'][0]['lqa_code'] = 'wrong'
        self.write()
        with self.assertRaisesRegex(ValueError, 'Conflicting'):
            r.prepare(self.kb, self.profile)

    def test_changed_codes(self):
        self.vendors['technical_affiliates'][0]['codes_by_crc']['1'] = '001'
        self.write()
        with self.assertRaisesRegex(ValueError, 'affiliate_codes'):
            r.prepare(self.kb, self.profile)

    def test_duplicate_codes_and_json_keys(self):
        self.errors['processing_error_codes'] *= 2
        self.write()
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            r.prepare(self.kb, self.profile)
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            r.decode(b'{"name":"a","name":"b"}')

    def test_extension(self):
        schema = b'''<schema xmlns="http://www.w3.org/2001/XMLSchema">
          <complexType name="DEAL_SET_SERVICE_DETAIL"><sequence>
          <element name="Time" type="decimal" minOccurs="0"/></sequence></complexType></schema>'''
        self.profile['extension_sha256'] = r.sha(schema)
        (self.kb / r.FIELDS).write_text(json.dumps({
            'release': 'synthetic', 'source': {'document': 'local'}, 'reference_format': 1,
            'reference_type': 'response_field_inventory',
            'fields': [dict(id='example', name='test:DEAL_SET_SERVICE_DETAIL', parent='Root',
                            cardinality='0:1', business_context='test', source={'sheet': 'sheet'},
                            path='Root/test:DEAL_SET_SERVICE_DETAIL', interpretation_status='metadata_only')]}))
        docs, report = r.prepare(self.kb, self.profile, schema)
        self.assertIsNone(report['polling_unit'])
        self.assertEqual(docs[r.FIELDS]['fields'][-1]['interpretation_status'], 'review_required')
        with self.assertRaisesRegex(ValueError, 'revision'):
            r.prepare(self.kb, self.profile, schema + b' ')


if __name__ == '__main__':
    unittest.main()
