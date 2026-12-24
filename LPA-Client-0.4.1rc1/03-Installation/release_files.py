"""Local release verification and side-by-side file updates. Standard library only."""
from hashlib import sha256
from pathlib import Path
import re
import shutil
import stat
import tempfile
import zipfile

MANIFEST = 'SHA256SUMS'


def digest(data):
    return sha256(data).hexdigest()


def parse(data):
    items, seen = {}, set()
    for line in data.decode('utf-8').splitlines():
        checksum, sep, name = line.partition('  ')
        if not sep or not re.fullmatch('[a-f0-9]{64}', checksum):
            raise ValueError('Invalid SHA256SUMS row')
        parts = name.split('/')
        if (not all(re.fullmatch(r'[A-Za-z0-9_.-]+', p) and not p.endswith('.') and
                    not re.fullmatch(r'(?i:con|prn|aux|nul|com\d|lpt\d)(?:\..*)?', p) for p in parts)
                or name.casefold() in seen or name.casefold() == MANIFEST.casefold()):
            raise ValueError('Unsafe or duplicate path')
        items[name] = checksum
        seen.add(name.casefold())
    if not {'VERSION', 'Run.py', 'README.md'} <= items.keys():
        raise ValueError('Incomplete distribution')
    return items


def verified(root):
    path = root / MANIFEST
    if path.is_symlink():
        raise ValueError('Linked manifest')
    data = path.read_bytes()
    items = parse(data)
    for name, expected in items.items():
        p = root
        for part in name.split('/'):
            p = p / part
            if p.is_symlink() or getattr(p, 'is_junction', lambda: False)():
                raise ValueError('Unexpected link in ' + name)
        if not p.is_file() or digest(p.read_bytes()) != expected:
            raise ValueError('Missing or changed file ' + name)
    for p in root.rglob('*'):
        if p.is_symlink() or getattr(p, 'is_junction', lambda: False)():
            raise ValueError('Untracked link')
        if p.is_file() and p != path and p.name != '.DS_Store' and p.relative_to(root).as_posix() not in items:
            raise ValueError('Unexpected file ' + str(p))
    return digest(data), items


def update(root, archive, trusted_hash, dest):
    dest = dest.resolve()
    if dest.exists() or dest.is_relative_to(root):
        raise ValueError('Choose a fresh directory outside the installed copy')
    base, old = verified(root)
    with archive.open('rb') as stream:
        if digest(stream.read()) != trusted_hash.lower():
            raise ValueError('Update digest mismatch')
        stream.seek(0)
        with zipfile.ZipFile(stream) as z:
            names = z.namelist()
            if len(set(names)) != len(names) or any(stat.S_ISLNK(i.external_attr >> 16) for i in z.infolist()):
                raise ValueError('Duplicate entry or link')
            if not {'BASE', MANIFEST} <= set(names) or z.read('BASE').decode() != base:
                raise ValueError('Incorrect baseline')
            data = z.read(MANIFEST)
            new = parse(data)
            changes = {k for k in new if old.get(k) != new[k]}
            if 'VERSION' not in changes or set(names) != {'BASE', MANIFEST} | {'files/' + k for k in changes}:
                raise ValueError('Unexpected payload or unchanged version')
            with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
                stage = Path(tmp) / 'release'
                stage.mkdir()
                for name in new:
                    target = stage / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    if name in changes:
                        target.write_bytes(z.read('files/' + name))
                    else:
                        shutil.copyfile(root / name, target)
                (stage / MANIFEST).write_bytes(data)
                verified(stage)
                if dest.exists():
                    raise FileExistsError(dest)
                stage.rename(dest)
    print('Prepared', dest, 'with', len(changes), 'changed files. Review before switching.')
