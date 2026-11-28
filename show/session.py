from contextlib import closing, contextmanager
from dataclasses import dataclass
import sqlite3


SCREEN_IDS = ('left', 'right')


class Problem(Exception):
    def __init__(self, status, code, **details):
        super().__init__(code)
        self.status = status
        self.body = {'error': code, **details}


@dataclass(frozen=True)
class ShowSession:
    show: str
    release_id: str
    load_request_id: str
    beat: int
    review_id: str | None
    screens: dict[str, str]
    confirmed: frozenset[str]

    @property
    def ready(self):
        return self.confirmed == set(SCREEN_IDS)


class SessionStore:
    def __init__(self, path):
        self.path = path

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
                CREATE TABLE IF NOT EXISTS shows (
                    show_id TEXT PRIMARY KEY,
                    release_id TEXT NOT NULL REFERENCES releases(release_id),
                    load_request_id TEXT NOT NULL,
                    beat INTEGER NOT NULL DEFAULT 0,
                    review_id TEXT
                )
            ''')
            db.execute('''
                CREATE TABLE IF NOT EXISTS show_screens (
                    show_id TEXT NOT NULL REFERENCES shows(show_id),
                    screen TEXT NOT NULL,
                    language TEXT NOT NULL,
                    confirmed INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (show_id, screen)
                )
            ''')

    def read_show(self, db, show, *, required=True):
        row = db.execute('SELECT * FROM shows WHERE show_id = ?', (show,)).fetchone()
        if row is None:
            if required:
                raise Problem(404, 'show_not_found', show=show)
            return None
        displays = db.execute('''
            SELECT screen, language, confirmed FROM show_screens
            WHERE show_id = ? ORDER BY screen
        ''', (show,)).fetchall()
        return ShowSession(
            show=show, release_id=row['release_id'], load_request_id=row['load_request_id'],
            beat=row['beat'], review_id=row['review_id'],
            screens={item['screen']: item['language'] for item in displays},
            confirmed=frozenset(item['screen'] for item in displays if item['confirmed']),
        )

    def bind_show(self, db, show, release_id, screens, request_id):
        existing = self.read_show(db, show, required=False)
        if existing is not None:
            if (existing.release_id, existing.screens) != (release_id, screens):
                raise Problem(409, 'show_load_conflict', show=show)
            return existing
        db.execute('''
            INSERT INTO shows (show_id, release_id, load_request_id) VALUES (?, ?, ?)
        ''', (show, release_id, request_id))
        db.executemany('''
            INSERT INTO show_screens (show_id, screen, language) VALUES (?, ?, ?)
        ''', ((show, screen, screens[screen]) for screen in SCREEN_IDS))
        return self.read_show(db, show)

    def save_load_ack(self, db, show, screen):
        db.execute('''
            UPDATE show_screens SET confirmed = 1 WHERE show_id = ? AND screen = ?
        ''', (show, screen))

    def set_closed(self, db, show, review_id):
        db.execute('UPDATE shows SET review_id = ? WHERE show_id = ?', (review_id, show))
