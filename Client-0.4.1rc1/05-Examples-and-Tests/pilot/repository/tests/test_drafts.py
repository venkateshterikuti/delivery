import unittest
from app import save_draft

class DraftTests(unittest.TestCase):
    def test_saving_a_draft_preserves_the_callers_data(self):
        data={'application_id':'synthetic-app','borrowers':[{'firstName':'Example'}]}
        saved=save_draft(data)
        saved['application']['borrowers'][0]['firstName']='Changed'
        self.assertEqual(data['borrowers'][0]['firstName'],'Example')
        self.assertEqual(saved['status'],'draft')
    def test_incomplete_draft_is_rejected(self):
        with self.assertRaises(ValueError):save_draft({})
