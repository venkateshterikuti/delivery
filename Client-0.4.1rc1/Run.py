"""Run from a verified source folder without installing the toolkit itself."""
import argparse
import importlib
import importlib.metadata as metadata
from pathlib import Path
import platform
import shutil
import sys
import unittest
import zipfile

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent
SETUP = ROOT / '03-Installation'
EXAMPLES = ROOT / '05-Examples-and-Tests'
sys.path[:0] = [str(SETUP), str(ROOT / '01-Application')]
from release_files import verified, update


def precheck(lab, config):
    print('Interpreter', sys.executable, platform.python_version(), platform.system(), platform.machine())
    issues = []
    if sys.prefix == sys.base_prefix or Path(sys.prefix).resolve().is_relative_to(ROOT):
        issues.append('Use a dedicated virtual environment outside this delivery.')
    if sys.version_info[:2] != (3, 12):
        issues.append('Use CPython 3.12 for the tested package locks.')
    requirements = SETUP / ('lab.txt' if lab else 'runtime.txt')
    for line in requirements.read_text().splitlines():
        name, expected = line.split('==')
        try:
            version = metadata.version(name)
        except metadata.PackageNotFoundError:
            version = 'missing'
        if version != expected:
            issues.append(f'{name} needs {expected}, found {version}')
    if not issues:
        for name in ['integration_tools.cli', 'lxml.etree', 'openpyxl', 'cryptography.hazmat.primitives.asymmetric.ed25519',
                     'tree_sitter', 'tree_sitter_java', 'tree_sitter_c_sharp'] + (['fastapi', 'sqlalchemy', 'sqlite3'] if lab else []):
            try:
                importlib.import_module(name)
            except (ImportError, OSError):
                issues.append('Cannot load ' + name)
    for executable in ['javac', 'java', 'dotnet', 'node']:
        print('Optional executable', executable, shutil.which(executable) or 'absent', '(version not checked)')
    if issues:
        print(*issues, sep='\n')
        print('See 03-Installation/AGENT-PRECHECK.md')
        return 2
    print('Python dependencies ready for', 'lab' if lab else 'runtime')
    if config:
        from integration_tools.cli import main
        return main(['--config', config, 'doctor'])
    print('External specifications unchecked. Source scans and tests only.')
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='action', required=True)
    commands.add_parser('verify')
    check = commands.add_parser('precheck')
    check.add_argument('--lab', action='store_true')
    check.add_argument('--config')
    commands.add_parser('test').add_argument('--config')
    cli = commands.add_parser('lpa', add_help=False)
    cli.add_argument('arguments', nargs=argparse.REMAINDER)
    patch = commands.add_parser('update')
    patch.add_argument('archive', type=Path)
    patch.add_argument('--sha256', required=True)
    patch.add_argument('--out', required=True, type=Path)
    if sys.argv[1:2] == ['lpa']:
        verified(ROOT)
        from integration_tools.cli import main as invoke
        return invoke(sys.argv[2:])
    args = parser.parse_args()
    if args.action == 'update':
        update(ROOT, args.archive, args.sha256, args.out)
        return 0
    identity, entries = verified(ROOT)
    print('Verified', len(entries), 'files. Manifest SHA-256', identity)
    if args.action == 'precheck':
        return precheck(args.lab, args.config)
    if args.action == 'test':
        suite = unittest.defaultTestLoader.discover(str(EXAMPLES / 'tests'))
        if args.config:
            from integration_tools.doctor import check_setup
            if not check_setup(args.config)['offline_inputs_verified']:
                raise ValueError('Unverified inputs. Run precheck --config with the external project.')
            from pack_checks import ApplicantTests
            ApplicantTests.config = Path(args.config).resolve()
            suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(ApplicantTests))
        return int(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (ValueError, OSError, ImportError, zipfile.BadZipFile) as exc:
        raise SystemExit(f'Stopped. {exc}. See 03-Installation/AGENT-PRECHECK.md')
