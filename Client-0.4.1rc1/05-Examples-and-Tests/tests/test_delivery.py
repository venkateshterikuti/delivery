"""Client acceptance checks. No pack, application execution or SDK required."""
from pathlib import Path
import unittest
from integration_tools.cli import parser, run
from integration_tools.change_control import reviewer_policy
from integration_tools.common import LPAError
from integration_tools.repository import inspect_repository
from integration_tools.trial import build_key

EXAMPLES = Path(__file__).resolve().parents[1]


class DeliveryChecks(unittest.TestCase):
    def check_client(self, name, file, method):
        repo = EXAMPLES / name
        before = inspect_repository(repo)
        args = ['onboard', str(repo)]
        report, code = run(parser().parse_args(args))
        self.assertEqual((code, report['status'], report['assembly_status']),
                         (2, 'SELECT_WORKFLOW', 'REVIEW_ASSEMBLY'))
        self.assertFalse(report['execution_performed'])
        self.assertEqual(report['assembly']['function'], method)
        report, code = run(parser().parse_args(args + [
            '--workflow-file', file, '--workflow-method', method, '--capture-plan']))
        self.assertEqual(code, 0)
        self.assertFalse(report['capture_preview']['can_apply'])
        self.assertIn(file, report['capture_preview']['diff'])
        self.assertEqual(before, inspect_repository(repo))

    def test_python(self):
        self.check_client('python', 'branch.py', 'prepare')

    def test_java(self):
        self.check_client('java', 'Intake.java', 'Intake.assemble')

    def test_dotnet(self):
        self.check_client('dotnet', 'Coop.cs', 'Desk.Review')

    def test_enterprise_requires_separation(self):
        with self.assertRaises(LPAError):
            build_key({'approval_mode': 'enterprise'})
        with self.assertRaises(LPAError):
            reviewer_policy({'approval_mode': 'enterprise', 'build_verifier': 'ff' * 32,
                             'code_reviewers': {'reviewer': 'ff' * 32}})


class PollAndPartyChecks(unittest.TestCase):
    def test_units_require_evidence(self):
        from integration_tools.client import PollPolicy
        for unit, basis in [(None, 'test'), ('minutes', 'test'), ('seconds', None), ('milliseconds', ' ')]:
            with self.assertRaises(LPAError):
                PollPolicy(unit,basis)
        self.assertEqual(PollPolicy('milliseconds','mock').seconds('1250'),1.25)
        self.assertEqual(PollPolicy('seconds','mock').seconds('1.25'),1.25)

    def test_separate_organization_scope(self):
        from integration_tools.binding_generation import source_pointer
        graph={'borrowers':'$/people','ownership':[],'organizations':'$/deal/participants'}
        field={'uid':'437','context':'','xpath':'MESSAGE/DEAL_SETS/PARTIES/PARTY/ROLES/ROLE/ROLE_DETAIL',
               'kind':'element','term':'PartyRoleType'}
        self.assertEqual(source_pointer('$/deal/participants/*/kind',field,graph),
                         ('@/kind',{'PARTY':'$/deal/participants'}))
        for pointer in ('$/people/*/kind','$/deal/participants/0/kind','$/kind'):
            with self.assertRaises(LPAError):
                source_pointer(pointer,field,graph)

    def test_organization_graph_has_own_collection(self):
        from integration_tools.applicants import check_graph
        from integration_tools.common import read_json
        from integration_tools.mapping import resolve
        graph=read_json(EXAMPLES/'pilot/profile.json')['application_graph']
        check_graph(dict(graph,organizations='$/companies'),resolve)
        for source in [graph['borrowers'],'@/employer','$/people/*/org',graph['ownership'][0]['source']]:
            with self.assertRaises(LPAError):
                check_graph(dict(graph,organizations=source),resolve)
