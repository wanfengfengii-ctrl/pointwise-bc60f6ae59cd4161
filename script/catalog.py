from contextlib import closing
import json
import sqlite3
from uuid import uuid4


class ReleaseCatalog:
    def __init__(self, path):
        self.path = path

    def initialize(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('''
                CREATE TABLE IF NOT EXISTS releases (
                    release_id TEXT PRIMARY KEY,
                    cards TEXT NOT NULL
                )
            ''')

    def add(self, cards):
        release_id = f'rel-{uuid4().hex}'
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(
                'INSERT INTO releases (release_id, cards) VALUES (?, ?)',
                (release_id, json.dumps(cards, ensure_ascii=False)),
            )
        return release_id

    def get(self, release_id, *, db=None):
        if db is None:
            with closing(sqlite3.connect(self.path)) as connection:
                return self.get(release_id, db=connection)
        row = db.execute(
            'SELECT cards FROM releases WHERE release_id = ?', (release_id,)
        ).fetchone()
        return json.loads(row[0]) if row is not None else None
