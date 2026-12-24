"""Executable local mock workflow and a complete reference application integration."""
from copy import deepcopy
from importlib.resources import files
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from .assistance import coverage, suggest_mappings
from .client import AssessmentClient, PollPolicy
from .common import LPAError, digest, file_hash, read_json, write_bytes, write_json
from .feedback import export_feedback
from .mapping import check_profile, resolve
from .approval import require_approval
from .mock_service import MockFMService, MockHeaderProvider, MockIdentityProvider, VirtualClock, SCENARIOS
from .repository import inspect_repository, plan_changes, _apply_plan, workflow_change
from .state import StateStore
from .upgrade import compare_catalogs

MOCK_BASIS='Explicit simulation: interval units are seconds; service unit remains unconfirmed.'


def run_mock(toolkit, profile, data, out, scenario='happy', resubmit=False):
    check_profile(profile, toolkit.catalog)
    require_approval(profile, data)
    if scenario not in SCENARIOS:raise LPAError('Unknown mock scenario')
    out=Path(out)
    if out.exists():raise LPAError('Mock run output must be a fresh directory')
    out.mkdir(parents=True,mode=0o700)
    clock=VirtualClock();identity=MockIdentityProvider(ttl=20)
    service=MockFMService(toolkit,identity,clock,scenario)
    policy=PollPolicy('seconds',MOCK_BASIS,max_retrievals=5,max_elapsed_seconds=180)
    client=AssessmentClient(toolkit,profile,service,MockHeaderProvider(identity),clock,StateStore(out/'state.sqlite'),policy)
    def identifier(role, fallback):
        pointer = profile.get("lifecycle_sources", {}).get(role)
        if not pointer:
            return data.get(role) or fallback
        value = resolve(pointer, data, data)
        if not isinstance(value, str) or not value.strip():
            raise LPAError("Configured lifecycle identifiers must be nonempty strings")
        return value
    loan_key = identifier("application_id", digest(data))
    operation = identifier("submission_id", digest([loan_key, data]))
    report=client.submit(loan_key,data,operation)
    def drain(report):
        while report['status']=='pending':
            due=report['transactions'][-1]['next_poll_at']
            clock.advance(max(0,due-clock.now()))
            report=client.poll(loan_key)
        return report
    report=drain(report)
    if resubmit and report['status']=='completed':
        report=drain(client.submit(loan_key,data,digest([operation, 'resubmit']),resubmit=True))
    report.update(mock_run_format=1,scenario=scenario,network_calls=0,mock_calls=service.calls,
                  mock_tokens_issued=identity.issued,service_acceptance='not_tested',
                  mock_assumptions=['Mock header X-Mock-LPA-Token and in-process token issuer are not an FM authentication contract.',
                                    MOCK_BASIS,'Responses and underwriting text are fabricated; the mock checks observable XML requirements but cannot verify external client facts.'])
    write_json(out/'assessment.json',report)
    write_json(out/'feedback.json',export_feedback(report))
    write_json(out/'coverage.json',coverage(toolkit.catalog,toolkit.rules,profile))
    for i,xml in enumerate(service.delivered_requests,1):write_bytes(out/f'request-{i}.xml',xml)
    write_json(out/'manifest.json',{'mock_delivery_format':1,'runtime_id':toolkit.identity,'profile_id':digest(profile),
                                  'files':[{'path':p.name,'sha256':file_hash(p)} for p in sorted(out.iterdir()) if p.is_file()]})
    return {'status':report['status'],'output':str(out),'scenario':scenario,'network_calls':0,
            'mock_calls':len(service.calls),'submission_ready':False}


def run_demo(toolkit, out):
    out=Path(out)
    if out.exists():raise LPAError('Demo output must be a fresh directory')
    source=Path(__file__).resolve().parents[2]/'05-Examples-and-Tests'/'pilot'
    profile=read_json(source/'profile.json');data=read_json(source/'application.json')
    out.mkdir(parents=True,mode=0o700)
    repository=out/'client-application'
    shutil.copytree(source/'repository',repository,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    write_json(out/'repository-before.json',inspect_repository(repository))
    write_json(out/'mapping-candidates.json',suggest_mappings(data,toolkit.catalog))
    change = workflow_change(repository, "app.py", "return {'status': 'not_connected'}",
                             "application", "integration.submit")
    changes=[change,
             {'path':'integration.py','content':files('integration_tools').joinpath('templates','integration-python.txt').read_text()},
             {'path':'lpa_profile.json','content':json.dumps(profile,indent=2)+'\n'},
             {'path':'application.json','content':json.dumps(data,indent=2)+'\n'},
             {'path':'tests/test_integration.py','content':files('integration_tools').joinpath('templates','pilot-test.txt').read_text()}]
    plan=plan_changes(repository,changes);write_json(out/'changes.json',plan);write_bytes(out/'changes.patch',plan['diff'].encode())
    write_json(out/'applied.json',_apply_plan(repository,plan))
    environment=dict(os.environ);environment['LPA_TOOLKIT_CONFIG']=str(toolkit.path)
    # Load the same reviewed application for the isolated synthetic trial.
    environment['PYTHONPATH']=str(Path(__file__).resolve().parents[1])
    environment['PYTHONDONTWRITEBYTECODE']='1'
    tests=subprocess.run([sys.executable,'-m','unittest','discover','-s','tests','-v'],cwd=repository,env=environment,
                         capture_output=True,text=True,timeout=60)
    write_bytes(out/'application-tests.log',(tests.stdout+tests.stderr).encode())
    if tests.returncode:raise LPAError('Reference application tests failed; inspect application-tests.log')
    write_json(out/'repository-after.json',inspect_repository(repository))
    scenario_results=[]
    expected={'happy':'completed','processing_error':'processing_error','http_400':'transport_error',
              'unauthorized':'transport_error','rate_limit':'transport_error','server_error':'transport_error',
              'malformed':'review_required','timeout_submit':'submission_unknown','timeout_get':'retrieval_unknown',
              'identifier_conflict':'review_required','partial_forever':'client_limit_reached'}
    for scenario in SCENARIOS:
        result=run_mock(toolkit,profile,data,out/'scenarios'/scenario,scenario,resubmit=scenario=='happy')
        if result['status']!=expected[scenario]:raise LPAError('Mock scenario did not reach its expected state')
        scenario_results.append(result)
    # An explicit synthetic spec change proves baseline impact/staleness handling; never changes source evidence.
    target=deepcopy(toolkit.catalog)
    changed=next(field for field in target['fields'] if field['key']==profile['mappings']['borrower-first']['field_key'])
    changed['notes']+='\nSYNTHETIC TEST CHANGE: new release requires mapping review.'
    target['catalog_id']=digest({k:v for k,v in target.items() if k!='catalog_id'})
    upgrade=compare_catalogs(toolkit.catalog,target,profile)
    write_json(out/'synthetic-upgrade.json',{'simulation':True,**upgrade})
    try:check_profile(profile,target)
    except LPAError:stale_rejected=True
    else:stale_rejected=False
    if not stale_rejected or 'borrower-first' not in upgrade['affected_mappings']:
        raise LPAError('Upgrade simulation did not flag the affected profile')
    draft=deepcopy(profile);draft['catalog_id']=target['catalog_id']
    draft['scope']['status']='unreviewed';draft['unresolved'].append('Review the explicit synthetic specification change before adoption.')
    write_json(out/'synthetic-migration-draft.json',draft)
    summary={'demo_format':1,'status':'passed','application_tests':'passed','scenarios':scenario_results,
             'repository_changes':len(plan['files']),'upgrade_simulation':'affected_mapping_found_and_stale_profile_rejected',
             'network_calls':0,'service_acceptance':'not_tested','submission_ready':False,
             'scope':'Reference Python application and in-process service; not arbitrary-repository or provider-host certification.'}
    write_json(out/'summary.json',summary)
    write_bytes(out/'README.md',b'''# End-to-end mock integration

The reference client application was inventoried, modified and tested. Its existing draft-saving behavior is preserved. The added adapter builds XML, validates it, submits to the in-process service, follows changing intervals, refreshes mock tokens, persists results and resubmits with stored identifiers.

- [Summary](summary.json)
- [Application changes](changes.patch)
- [Application tests](application-tests.log)
- [Successful assessment and resubmission](scenarios/happy/assessment.json)
- [Shareable structured feedback](scenarios/happy/feedback.json)
- [Synthetic upgrade impact](synthetic-upgrade.json)
- [Migration draft requiring review](synthetic-migration-draft.json)

The scenarios directory also contains expected validation, authentication, service, malformed-response, identity-conflict, uncertain-delivery and client-polling-limit outcomes. These are tests of client mechanics, not FM acceptance or underwriting decisions. No FM connections are made. Request XML and state databases contain local values and are not feedback exports.
''')
    return {'status':'passed','output':str(out),'scenarios':len(scenario_results),'network_calls':0,'submission_ready':False}
