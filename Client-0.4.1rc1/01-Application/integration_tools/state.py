"""Durable loan/transaction state with optimistic concurrency and private file creation."""
import json
import os
import sqlite3
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
from .common import LPAError


class StateStore:
    def __init__(self, path):
        path = Path(path)
        if path.is_symlink():
            raise LPAError('State file must not be a symlink')
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
        os.close(fd)
        self.path = path
        with self.connect() as db:
            db.execute('CREATE TABLE IF NOT EXISTS loans (loan_key TEXT PRIMARY KEY, revision INTEGER NOT NULL, record TEXT NOT NULL)')

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=5)
        try:
            with db:
                yield db
        finally:
            db.close()

    def get(self, key):
        if not isinstance(key, str) or not key.strip():
            raise LPAError('A nonblank local loan key is required')
        with self.connect() as db:
            row = db.execute('SELECT revision, record FROM loans WHERE loan_key=?', (key,)).fetchone()
        return {'revision': row[0], **json.loads(row[1])} if row else {'revision': 0, 'identifiers': {}, 'transactions': []}

    def put(self, key, record, expected_revision):
        content = deepcopy(record); content.pop('revision', None)
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT revision FROM loans WHERE loan_key=?', (key,)).fetchone()
            if (row[0] if row else 0) != expected_revision:
                raise LPAError('Loan state changed concurrently; reload before continuing')
            db.execute('INSERT OR REPLACE INTO loans VALUES (?,?,?)',
                       (key, expected_revision + 1, json.dumps(content, allow_nan=False)))
        return {'revision': expected_revision + 1, **content}
