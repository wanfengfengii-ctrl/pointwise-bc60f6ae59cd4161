from contextlib import closing, contextmanager
from dataclasses import dataclass
import json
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
    protected: bool = False
    protection_initial: dict | None = None
    handoff_seq: int = 0

    @property
    def ready(self):
        return self.confirmed == set(SCREEN_IDS)

    @property
    def pilot(self):
        return set(self.screens.values()) == {'both'}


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
            show_columns = {row['name'] for row in db.execute('PRAGMA table_info(shows)')}
            for name, declaration in (
                ('protected', 'INTEGER NOT NULL DEFAULT 0'),
                ('protection_initial', 'TEXT'),
                ('handoff_seq', 'INTEGER NOT NULL DEFAULT 0'),
            ):
                if name not in show_columns:
                    db.execute(f'ALTER TABLE shows ADD COLUMN {name} {declaration}')
            db.execute('''
                CREATE TABLE IF NOT EXISTS show_owners (
                    show_id TEXT NOT NULL REFERENCES shows(show_id),
                    language TEXT NOT NULL,
                    owner_screen TEXT NOT NULL,
                    epoch INTEGER NOT NULL,
                    PRIMARY KEY (show_id, language)
                )
            ''')
            db.execute('''
                CREATE TABLE IF NOT EXISTS handoffs (
                    request_id TEXT PRIMARY KEY,
                    show_id TEXT NOT NULL REFERENCES shows(show_id),
                    language TEXT NOT NULL,
                    from_screen TEXT NOT NULL,
                    to_screen TEXT NOT NULL,
                    status TEXT NOT NULL,
                    from_epoch INTEGER NOT NULL DEFAULT 0,
                    target_epoch INTEGER NOT NULL DEFAULT 0,
                    target_op_id TEXT,
                    release_op_id TEXT,
                    target_request_id TEXT,
                    target_receipt_id TEXT,
                    release_id TEXT,
                    receipt_id TEXT,
                    done_seq INTEGER,
                    UNIQUE (show_id, request_id)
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
        initial = json.loads(row['protection_initial']) if row['protection_initial'] else None
        return ShowSession(
            show=show, release_id=row['release_id'], load_request_id=row['load_request_id'],
            beat=row['beat'], review_id=row['review_id'],
            screens={item['screen']: item['language'] for item in displays},
            confirmed=frozenset(item['screen'] for item in displays if item['confirmed']),
            protected=bool(row['protected']), protection_initial=initial,
            handoff_seq=row['handoff_seq'],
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

    # ---- protection / ownership ----

    def read_owners(self, db, show):
        rows = db.execute('''
            SELECT language, owner_screen, epoch FROM show_owners WHERE show_id = ?
        ''', (show,)).fetchall()
        return {
            row['language']: {'owner': row['owner_screen'], 'epoch': row['epoch']}
            for row in rows
        }

    def owner_map(self, db, show):
        return {language: entry['owner']
                for language, entry in self.read_owners(db, show).items()}

    def save_owner(self, db, show, language, owner, epoch):
        db.execute('''
            INSERT INTO show_owners (show_id, language, owner_screen, epoch)
            VALUES (?, ?, ?, ?)
            ON CONFLICT (show_id, language)
            DO UPDATE SET owner_screen = excluded.owner_screen, epoch = excluded.epoch
        ''', (show, language, owner, epoch))

    def enable_protection(self, db, show, owners):
        db.execute('UPDATE shows SET protected = 1, protection_initial = ? WHERE show_id = ?',
                   (json.dumps(owners, sort_keys=True), show))
        for language, owner in owners.items():
            self.save_owner(db, show, language, owner, 1)

    # ---- handoffs ----

    def read_handoff(self, db, show, request_id):
        row = db.execute('''
            SELECT * FROM handoffs WHERE show_id = ? AND request_id = ?
        ''', (show, request_id)).fetchone()
        return dict(row) if row is not None else None

    def find_pending_handoff(self, db, show, language):
        row = db.execute('''
            SELECT * FROM handoffs
            WHERE show_id = ? AND language = ? AND status = 'pending'
            ORDER BY rowid LIMIT 1
        ''', (show, language)).fetchone()
        return dict(row) if row is not None else None

    def insert_handoff(self, db, show, request_id, language, from_screen, to_screen,
                       status='pending', from_epoch=0, target_epoch=0,
                       target_op_id=None, release_op_id=None, release_id=None):
        db.execute('''
            INSERT INTO handoffs
              (request_id, show_id, language, from_screen, to_screen, status,
               from_epoch, target_epoch, target_op_id, release_op_id, release_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (request_id, show, language, from_screen, to_screen, status,
              from_epoch, target_epoch, target_op_id, release_op_id, release_id))
        return self.read_handoff(db, show, request_id)

    def update_handoff(self, db, show, request_id, **fields):
        columns = ', '.join(f'{name} = ?' for name in fields)
        db.execute(f'UPDATE handoffs SET {columns} WHERE show_id = ? AND request_id = ?',
                   (*fields.values(), show, request_id))

    def pending_handoffs(self, db, show):
        rows = db.execute('''
            SELECT * FROM handoffs WHERE show_id = ? AND status = 'pending' ORDER BY rowid
        ''', (show,)).fetchall()
        return tuple(dict(row) for row in rows)

    def done_handoffs(self, db, show):
        rows = db.execute('''
            SELECT * FROM handoffs
            WHERE show_id = ? AND status = 'done' ORDER BY done_seq
        ''', (show,)).fetchall()
        return tuple(dict(row) for row in rows)

    def next_handoff_seq(self, db, show):
        db.execute('UPDATE shows SET handoff_seq = handoff_seq + 1 WHERE show_id = ?', (show,))
        return db.execute(
            'SELECT handoff_seq FROM shows WHERE show_id = ?', (show,)
        ).fetchone()['handoff_seq']
