"""Report missing or mismatched local inputs. Never copy, modify, fetch or run project files."""
import argparse
from collections import Counter
import csv
import hashlib
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent


def status(path, expected):
    try:
        if not path.exists():
            return 'MISSING'
        if not path.is_file():
            return 'NOT_FILE'
        with path.open('rb') as stream:
            actual = hashlib.file_digest(stream, 'sha256').hexdigest()
        return 'OK' if actual == expected else 'DIFFERENT'
    except OSError:
        return 'UNREADABLE'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, action='append', default=[],
                        help='Approved local old toolkit, LPA-tool or release root. Repeat if needed.')
    parser.add_argument('--inputs', type=Path, default=HERE.parent / 'authorized-inputs',
                        help='External input folder to check. Defaults to sibling authorized-inputs.')
    parser.add_argument('--missing-only', action='store_true', help='Hide verified destination files.')
    args = parser.parse_args()
    with (HERE/'INPUTS.csv').open(encoding='utf-8-sig', newline='') as stream:
        rows = list(csv.DictReader(stream))
    if len(rows) != 25 or len({row['Relative destination'] for row in rows}) != len(rows):
        parser.error('Incomplete or duplicate input list. Obtain a verified guide.')
    roots = []
    for folder in args.source:
        for site in (folder, folder/'lpa-integration-toolkit', folder/'LPA-tool/lpa-integration-toolkit'):
            if site.is_dir() and site not in roots:
                roots.append(site)
    totals = Counter()
    for row in rows:
        optional = row['Action'] == 'OPTIONAL'
        relative = Path(row['Relative destination'])
        if relative.is_absolute() or relative.drive or '..' in relative.parts or '\\' in str(row['Relative destination']):
            parser.error('Invalid relative input path.')
        target = args.inputs / relative
        expected = row['SHA256']
        result = status(target, expected)
        if result == 'OK':
            totals['optional' if optional else 'verified'] += 1
            if not args.missing_only:
                print('OK', target)
            continue
        if not optional:
            totals['open'] += 1
        possible = [site / relative for site in roots]
        if optional:
            possible.extend(site.parent / relative for site in roots if site.name == 'lpa-integration-toolkit')
        match = None
        print('OPTIONAL' if optional else row['Action'], result, target)
        for src in dict.fromkeys(possible):
            state = status(src, expected)
            if state == 'OK':
                match = src
                break
            if state != 'MISSING':
                print('  Source', state, src)
        if match:
            print('  Verified source', match)
            if result == 'MISSING':
                print('  Copy to', target)
                if not optional:
                    totals['available'] += 1
            else:
                print('  Preserve the current file. Resolve the difference in a fresh authorized folder.')
        elif args.source:
            print('  No matching source found at the checked locations.')
    print('Verified %d/24 in destination. Open %d. Available to copy %d. Optional feedback %d/1.' %
          (totals['verified'], totals['open'], totals['available'], totals['optional']))
    print('Read-only check. Run the toolkit doctor after preparing the pack.')
    return 2 if totals['open'] else 0


if __name__ == '__main__':
    sys.exit(main())
