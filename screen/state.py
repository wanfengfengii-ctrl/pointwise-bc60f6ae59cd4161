from contextlib import closing, contextmanager
import json
import sqlite3


class ScreenConflict(Exception):
    pass


def empty_frame():
    return {'text': None, 'source': None}


class ScreenStore:
    def __init__(self, path, screen):
        self.path = path
        self.screen = screen

    @contextmanager
    def transaction(self, *, write=True):
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            db.execute('PRAGMA foreign_keys = ON')
            with db:
                db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
                yield db

    def initialize(self):
        with self.transaction() as db:
            db.execute('''
                CREATE TABLE IF NOT EXISTS installations (
                    show_id TEXT PRIMARY KEY,
                    release_id TEXT NOT NULL,
                    language TEXT NOT NULL,
                    cards TEXT NOT NULL,
                    frame TEXT NOT NULL,
                    seq INTEGER NOT NULL DEFAULT 0
                )
            ''')
            db.execute('''
                CREATE TABLE IF NOT EXISTS screen_receipts (
                    request_id TEXT PRIMARY KEY,
                    receipt_id TEXT NOT NULL UNIQUE,
                    show_id TEXT NOT NULL REFERENCES installations(show_id),
                    seq INTEGER NOT NULL,
                    identity TEXT NOT NULL,
                    body TEXT NOT NULL,
                    UNIQUE (show_id, seq)
                )
            ''')

    def read_screen(self, db, show, *, required=True):
        row = db.execute('SELECT * FROM installations WHERE show_id = ?', (show,)).fetchone()
        if row is None:
            if required:
                raise ScreenConflict('screen_not_loaded_for_show')
            return None
        return {
            'show': show, 'screen': self.screen, 'release_id': row['release_id'],
            'language': row['language'], 'cards': json.loads(row['cards']),
            'frame': json.loads(row['frame']), 'seq': row['seq'],
        }

    def save_install(self, db, show, release_id, language, cards):
        existing = self.read_screen(db, show, required=False)
        if existing is not None:
            if (existing['release_id'], existing['language'], existing['cards']) != (
                release_id, language, cards
            ):
                raise ScreenConflict('screen_load_conflict')
            return
        db.execute('''
            INSERT INTO installations (show_id, release_id, language, cards, frame)
            VALUES (?, ?, ?, ?, ?)
        ''', (
            show, release_id, language, json.dumps(cards, ensure_ascii=False),
            json.dumps(empty_frame()),
        ))

    def set_frame(self, db, show, frame):
        updated = db.execute('''
            UPDATE installations SET frame = ?, seq = seq + 1 WHERE show_id = ?
        ''', (json.dumps(frame, ensure_ascii=False), show))
        if updated.rowcount != 1:
            raise ScreenConflict('screen_not_loaded_for_show')
        return db.execute(
            'SELECT seq FROM installations WHERE show_id = ?', (show,)
        ).fetchone()['seq']
