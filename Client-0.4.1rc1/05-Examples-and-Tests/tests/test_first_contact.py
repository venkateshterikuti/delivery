"""Offline first-contact discovery, abstention, graph validation and preview controls."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

from integration_tools.cli import parser, run
from integration_tools.common import LPAError
from integration_tools.relationship_discovery import recover
from integration_tools.workflow_discovery import scan


class RelationshipTests(unittest.TestCase):
    def setUp(self):
        self.samples = [{"parties":[
            {"id":i, "firms":[{"id":"shared"}],
             "flows":[{"firmKey":"shared","applies":True,"monthly":str(month+i)},
                      {"firmKey":None,"applies":False,"monthly":"200"}]}
            for i in (1,2)]} for month in (100,150)]
        self.evidence = {"tables":[
            {"name":"payout", "foreign_keys":[{"table":"firm","column":"case_ref, local",
                                                "references":"case_ref, firm_id"}]},
            {"name":"firm","foreign_keys":[]}],
            "field_traces":[{"output":"firmKey","table":"payout","column":"local","basis":"direct"},
                            {"output":"id","table":"firm","column":"firm_id","basis":"direct"}]}

    def infer(self):
        return recover(self.samples, {"fields":[]}, self.evidence)

    def test_reused_local_key_and_exact_join(self):
        original = deepcopy(self.samples)
        graph, proof = self.infer()
        self.assertEqual(graph["employment_indicator"],"@/applies")
        self.assertEqual(proof["links_per_capture"],[2,2])
        self.assertEqual(self.samples,original)
        self.assertNotIn("shared",str(proof))

    def test_needs_corroborating_evidence(self):
        self.evidence["field_traces"].clear()
        self.assertIsNone(self.infer()[0])

    def test_mismatched_job_even_in_second_capture(self):
        self.samples[1]["parties"][1]["firms"][0]["id"]="second"
        self.assertIsNone(self.infer()[0])

    def test_refuses_incomplete_evidence(self):
        self.samples.pop()
        self.assertIsNone(self.infer()[0])

    def test_rejects_ambiguous_boolean(self):
        for p in self.samples[0]["parties"]:
            for row in p["flows"]:
                row["copy"]=row["applies"]
        self.assertIsNone(self.infer()[0])

    def test_unresolved_owners_never_form_a_binding(self):
        for sample in self.samples:
            sample["pool"]=[{"members":[1,2]}]
        graph, reason=self.infer()
        self.assertIsNone(graph)
        self.assertFalse(reason["ownership_verified"])
        self.assertIn("partial_structure",reason)

    def test_missing_or_wrong_income_shape(self):
        self.samples[1]["parties"][1]["flows"]=None
        self.assertIsNone(self.infer()[0])


class AssemblyTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.repo=Path(folder.name)
        self.file=self.repo/"source.py"
        self.source='def make(payload):\n    obj = dict(payload)\n    return obj\n'
        self.file.write_text(self.source)

    def command(self,*args):
        return run(parser().parse_args(["onboard",str(self.repo),"--capture-plan",*args]))

    def preview(self):
        return self.command("--workflow-file","source.py","--workflow-method","make")

    def test_discovery_preserves_separate_code_decision(self):
        result=scan(self.repo)
        self.assertIsNone(result["selected"])
        self.assertEqual(result["assembly"]["function"],"make")
        self.assertFalse(result["execution_performed"])
        with self.assertRaises(LPAError):
            self.command()
        preview,status=self.preview()
        self.assertEqual(status,0)
        self.assertFalse(preview["capture_preview"]["can_apply"])
        self.assertIn("LpaLocalCapture.observe(obj)",preview["capture_preview"]["diff"])
        self.assertEqual(self.file.read_text(),self.source)
        self.assertEqual(list(self.repo.iterdir()),[self.file])

    def test_never_executes_module(self):
        self.file.write_text('raise RuntimeError("client loaded")\n'+self.source)
        self.assertEqual(self.preview()[1],0)

    def test_duplicate_candidates_require_explicit_selection(self):
        self.file.write_text(self.source+self.source.replace("make","other"))
        self.assertIsNone(scan(self.repo)["assembly"])
        self.assertEqual(self.preview()[1],0)
        self.file.write_text(self.source*2)
        with self.assertRaises(LPAError):
            self.preview()

    def test_skip_get_and_unsupported_route(self):
        for decorator in ("@router.get('/')","@unsupported"):
            self.file.write_text("from fastapi import APIRouter\nrouter=APIRouter()\n"+decorator+"\n"+self.source)
            self.assertIsNone(scan(self.repo)["assembly"])

    def test_existing_hook_and_partial_scan_block_proposal(self):
        self.file.write_text("class LpaLocalCapture: pass\n"+self.source)
        with self.assertRaises(LPAError):
            self.preview()
        self.file.write_text(self.source)
        (self.repo/"broken.py").write_text("def bad(\n")
        with self.assertRaises(LPAError):
            self.preview()

    def test_no_crossing_into_adapter_mode(self):
        self.file.write_text("class Adapter:\n    def submit(self,item): return item\n"+
                             self.source.replace("make(payload)","make(payload, gateway: Adapter)"))
        self.assertTrue(scan(self.repo)["selected"])
        with self.assertRaises(LPAError):
            self.preview()


class AdvisoryTests(unittest.TestCase):
    def test_late_owner_collection_blocks_recovery(self):
        fixture = RelationshipTests()
        fixture.setUp()
        fixture.samples[-1]["unseen"] = [{"holders":[1,2]}]
        self.assertIsNone(fixture.infer()[0])

    def test_format_lead_is_scoped_and_never_mutates_candidate(self):
        from unittest.mock import patch
        from integration_tools.first_contact import review_leads
        fixture = RelationshipTests()
        fixture.setUp()
        graph, _ = fixture.infer()
        path = "$/parties/*/flows/*/monthly"
        report = dict(fields=[dict(path=path, types=["string"], draft_blocker="No match", candidates=[])])
        initial = deepcopy(report)
        catalog = {"fields":[dict(key="income",term="PaymentAmount",conditionality="C"),
                             dict(key="outside",term="MonthlyAmount",conditionality="C")]}
        specs = [dict(field_key=key,uid=key,format="Amount 9.2",enums=[]) for key in ("income","outside")]
        def scope(field, graph):
            return ("$/parties/*/flows/*" if field["key"]=="income" else "$", {})
        with patch("integration_tools.first_contact.compile_requirements", return_value={"fields":specs}), \
             patch("integration_tools.first_contact.record_scope", side_effect=scope), \
             patch("integration_tools.first_contact.sample_check", return_value=("", "")):
            result=review_leads(fixture.samples,catalog,report,{"application_graph":graph},{"schema_exceptions":{}})
            self.assertEqual([r[4] for r in result],["income"])
            self.assertEqual(result[0][2],"Advisory only")
            self.assertEqual(report,initial)
            self.assertEqual(review_leads(fixture.samples,catalog,report,{"application_graph":graph},
                                          {"schema_exceptions":{"income":"unresolved"}}),[])

    def test_async_capture_keeps_await(self):
        from integration_tools.capture_plan import verification_example
        code=verification_example({"language":"python","await":True})
        self.assertIn("await invoke()",code)
        compile(code,"<verification>","exec")
