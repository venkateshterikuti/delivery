"""Generate reviewed local data outside the distribution, using local inputs only."""
import argparse
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / '01-Application'), str(HERE)]
from integration_tools.catalog import build_catalog
from integration_tools.common import read_json, write_json
from integration_tools.doctor import check_setup
from extract_feedback import extract


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--inputs', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--feedback', type=Path)
    parser.add_argument('--catalog-only', action='store_true')
    args = parser.parse_args()
    target = args.out.resolve()
    if target.exists() or target.is_relative_to(HERE.parent):
        parser.error('Choose a fresh output directory outside this delivery.')
    config = read_json(HERE / 'lpa-project.template.json')
    paths = ('workbook', 'schema_root', 'response_schema_root', 'response_schema_manifest',
             'error_reference', 'credit_vendor_reference')
    missing = []
    for key in paths[:2] if args.catalog_only else paths:
        path = (args.inputs.resolve() / config[key]).resolve()
        if not (path.is_dir() if key.endswith('_root') else path.is_file()):
            missing.append(str(path))
        config[key] = str(path)
    if missing:
        parser.error('Missing local inputs\n' + '\n'.join(missing))
    catalog = build_catalog(Path(config['workbook']), Path(config['schema_root']), config['release'])
    rules = read_json(HERE / config['rules'])
    if catalog['catalog_id'] != rules['catalog_id']:
        parser.error('Unexpected catalog identity. Obtain the matching reviewed policy and sources.')
    feedback = extract(args.feedback) if args.feedback else None
    target.mkdir(mode=0o700)
    write_json(target / config['catalog'], catalog)
    print('Generated', len(catalog['fields']), 'fields for', catalog['catalog_id'])
    if feedback:
        config['feedback_reference'] = 'feedback-messages.json'
        (target / config['feedback_reference']).write_bytes(
            (json.dumps(feedback, indent=2, ensure_ascii=False) + '\n').encode())
    if args.catalog_only:
        print('Catalog only. No runtime configuration prepared.')
        return
    (target / config['rules']).write_bytes((HERE / config['rules']).read_bytes())
    project = target / 'lpa-project.json'
    write_json(project, config)
    report = check_setup(project)
    if not report['offline_inputs_verified']:
        print(json.dumps(report, indent=2))
        raise SystemExit('Setup failed. Quarantine the output and correct the sources.')
    print('Verified offline configuration', project)


if __name__ == '__main__':
    main()
