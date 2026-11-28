from contextlib import closing, contextmanager
import json
import sqlite3

from script.intake import LANGUAGES


class ScreenConflict(Exception):
    pass


class ProtectionNotDisplayed(ScreenConflict):
    """The screen does not currently show the language it was asked to protect."""

    def __init__(self, language):
        self.language = language
        super().__init__('protect_not_displayed')


class ScreenBlocked(ScreenConflict):
    """A replacement would remove a language this screen still has to protect."""

    def __init__(self, languages):
        self.languages = tuple(sorted(languages))
        super().__init__('screen_obligation_blocked')

    def blocking_languages(self):
        return list(self.languages)


def empty_column():
    return {'text': None, 'source': None}


def empty_frame():
    return empty_column()


def split_empty_frame():
    return {language: empty_column() for language in LANGUAGES}


def is_multi_language(language):
    return language == 'both'


def empty_frame_for(language):
    return split_empty_frame() if is_multi_language(language) else empty_frame()


def frame_languages(language):
    return list(LANGUAGES) if is_multi_language(language) else [language]


def is_split_frame(frame):
    return (isinstance(frame, dict) and set(frame) == set(LANGUAGES)
            and all(isinstance(column, dict) for column in frame.values()))


def is_empty_column(column):
    return column == empty_column()


def column_displayed(column):
    return column.get('text') is not None or column.get('source') is not None


def displayed_languages(frame):
    if is_split_frame(frame):
        return {language for language in LANGUAGES if column_displayed(frame[language])}
    return {'*'} if column_displayed(frame) else set()


def normalize_cards(language, cards):
    if is_multi_language(language):
        return {lang: list(cards[lang]) for lang in LANGUAGES}
    return {language: list(cards)}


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
            db.execute('''
                CREATE TABLE IF NOT EXISTS screen_marks (
                    show_id TEXT NOT NULL REFERENCES installations(show_id),
                    request_id TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    body TEXT NOT NULL,
                    PRIMARY KEY (show_id, request_id)
                )
            ''')
            columns = {row['name'] for row in db.execute('PRAGMA table_info(installations)')}
            for name, declaration in (
                ('obligations', "TEXT NOT NULL DEFAULT '{}'"),
                ('origins', "TEXT NOT NULL DEFAULT '{}'"),
            ):
                if name not in columns:
                    db.execute(f'ALTER TABLE installations ADD COLUMN {name} {declaration}')

    def read_screen(self, db, show, *, required=True):
        row = db.execute('SELECT * FROM installations WHERE show_id = ?', (show,)).fetchone()
        if row is None:
            if required:
                raise ScreenConflict('screen_not_loaded_for_show')
            return None
        language = row['language']
        cards = json.loads(row['cards'])
        if not isinstance(cards, dict):
            cards = {language: cards}
        return {
            'show': show, 'screen': self.screen, 'release_id': row['release_id'],
            'language': language, 'languages': frame_languages(language),
            'cards': cards, 'frame': json.loads(row['frame']), 'seq': row['seq'],
            'obligations': json.loads(row['obligations']) if row['obligations'] else {},
            'origins': json.loads(row['origins']) if row['origins'] else {},
        }

    def public_state(self, state):
        cards = state['cards']
        if not is_multi_language(state['language']):
            cards = cards[state['language']]
        return {
            'show': state['show'], 'screen': state['screen'],
            'release_id': state['release_id'], 'language': state['language'],
            'cards': cards, 'frame': state['frame'], 'seq': state['seq'],
        }

    def inspection(self, state):
        return {
            'show': state['show'], 'screen': state['screen'],
            'release_id': state['release_id'], 'language': state['language'],
            'frame': state['frame'], 'seq': state['seq'],
            'obligations': state['obligations'], 'origins': state['origins'],
        }

    def save_install(self, db, show, release_id, language, cards):
        normalized = normalize_cards(language, cards)
        existing = self.read_screen(db, show, required=False)
        if existing is not None:
            if (existing['release_id'], existing['language'], existing['cards']) != (
                release_id, language, normalized
            ):
                raise ScreenConflict('screen_load_conflict')
            return
        db.execute('''
            INSERT INTO installations
              (show_id, release_id, language, cards, frame, obligations, origins)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (
            show, release_id, language, json.dumps(normalized, ensure_ascii=False),
            json.dumps(empty_frame_for(language)),
            json.dumps({}), json.dumps({}),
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

    def save_origins(self, db, show, origins):
        db.execute('UPDATE installations SET origins = ? WHERE show_id = ?', (
            json.dumps(origins, ensure_ascii=False), show,
        ))

    def save_obligations(self, db, show, obligations):
        db.execute('UPDATE installations SET obligations = ? WHERE show_id = ?', (
            json.dumps(obligations, ensure_ascii=False), show,
        ))

    def read_mark(self, db, show, request_id):
        row = db.execute('''
            SELECT kind, body FROM screen_marks WHERE show_id = ? AND request_id = ?
        ''', (show, request_id)).fetchone()
        return {'kind': row['kind'], **json.loads(row['body'])} if row is not None else None

    def save_mark(self, db, show, request_id, kind, body):
        db.execute('''
            INSERT INTO screen_marks (show_id, request_id, kind, body)
            VALUES (?, ?, ?, ?)
        ''', (show, request_id, kind, json.dumps(body, ensure_ascii=False)))
