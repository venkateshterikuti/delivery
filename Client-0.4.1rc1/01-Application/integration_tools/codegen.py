"""Generate local language bridges to the shared deterministic runtime."""
from importlib.resources import files
from pathlib import Path
from .common import LPAError, digest, file_hash, write_bytes, write_json
from .mapping import check_profile

TEMPLATES = {'python': [('python.txt', 'lpa_client.py')],
             'javascript': [('node.txt', 'lpa_client.mjs')],
             'typescript': [('node.txt', 'lpa_client.mts')],
             'java': [('java.txt', 'OfflineLpa.java')],
             'csharp': [('csharp.txt', 'Program.cs'), ('csharp-project.txt', 'OfflineLpa.csproj')]}


def generate_client(language, profile, catalog, out, *, keys=None, repository=None, workflow_file=None):
    if language not in TEMPLATES:
        raise LPAError('Supported languages: ' + ', '.join(TEMPLATES))
    check_profile(profile, catalog)
    from .approval import require_approval
    require_approval(profile)
    if keys or profile.get("onboarding",{}).get("reviewers_id"):
        from .change_control import authorization
        from .onboarding import check_repository_approval
        from .repository import _check_code_review
        from .common import read_json
        if not repository:
            raise LPAError("Signed code generation requires a reviewed repository")
        check_repository_approval(profile,repository,workflow_file)
        session = Path(profile["mapping_review"]["workbook_path"]).parent
        plan = read_json(session/"plan.json")
        _check_code_review(plan,profile)
        authorization(profile,keys)
        if (session/"rollback.json").exists() or read_json(session/"approved.json")!=profile or language!=plan["language"]:
            raise LPAError("Generate only for the current approved workflow and language")
    directory = Path(out)
    if directory.exists():
        raise LPAError('Client scaffold output must be a fresh directory')
    directory.mkdir(parents=True, mode=0o700)
    for source, destination in TEMPLATES[language]:
        write_bytes(directory / destination, files('integration_tools').joinpath('templates', source).read_bytes())
    write_json(directory / 'profile.json', profile)
    commands = {'python': 'python lpa_client.py', 'java': 'java OfflineLpa.java',
                'javascript': 'node lpa_client.mjs', 'typescript': 'node lpa_client.mts',
                'csharp': 'dotnet run --project OfflineLpa.csproj --'}
    instructions = f'''# Local LPA {language} bridge

This generated scaffold invokes the installed Python toolkit with an argument array and no shell. Mapping, XML generation, XSD checks and response interpretation use the same runtime in every language. It contains no HTTP client, OAuth grant, submit call or live polling scheduler.

Run from this directory, using the Python executable where the toolkit is installed:

```sh
{commands[language]} /path/to/python /path/to/toolkit/lpa-project.json build /path/to/client.json /path/to/request.xml /path/to/report.json
{commands[language]} /path/to/python /path/to/toolkit/lpa-project.json response /path/to/saved-response.xml /path/to/analysis.json 200
{commands[language]} /path/to/python /path/to/toolkit/lpa-project.json replay /path/to/scenario.json /path/to/replay.json
{commands[language]} /path/to/python /path/to/toolkit/lpa-project.json mock /path/to/client.json /path/to/new-mock-run
```

The build and mock operations use the adjacent reviewed profile.json. Mock builds XML and runs a complete assessment against an in-process service, including polling, simulated token refresh and persisted results. See docs/MOCK_INTEGRATION.md in the toolkit for application wiring and resubmission mappings. Exit 0 means implemented checks passed; exit 2 means failure or required review. Read the report; a passing request is still marked submission_ready=false because business coverage is partial. Keep request/report paths distinct and check request_written before consuming XML. An existing XML output is preserved after a failed build.

Use Node 24+ for JavaScript or TypeScript. Python requires 3.11+, Java uses Java 11+ source-file mode, and C# targets .NET 8. The synthetic V4 lab tests the bridges with Python, Java 21 and .NET 8. Validate the generated sources in the client toolchain before use. No runtime/toolchain downloads occur automatically.

The profile is pinned to catalog {catalog['catalog_id']}. Preserve it for upgrade comparisons. Generated code is a local integration bridge, not a complete network SDK. No FM API access is authorized by this scaffold.
'''
    write_bytes(directory / 'README.md', instructions.encode())
    write_json(directory / 'manifest.json', {'scaffold_format': 1, 'language': language,
        'catalog_id': catalog['catalog_id'], 'profile_sha256': digest(profile), 'transport': 'offline_only',
        'files': [{'path': p.name, 'sha256': file_hash(p)} for p in sorted(directory.iterdir()) if p.is_file()]})
    return {'status': 'generated', 'language': language, 'output': str(directory), 'transport': 'offline_only'}
