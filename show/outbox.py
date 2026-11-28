from dataclasses import asdict, dataclass
import json
from uuid import uuid4


@dataclass(frozen=True)
class DispatchOrder:
    order_id: str
    show: str
    screen: str
    release_id: str
    language: str
    beat: int
    request_id: str
    frame: dict
    languages: tuple = ()

    def to_dict(self):
        return asdict(self)


def _read_order(row):
    languages = json.loads(row['languages']) if row['languages'] else []
    return DispatchOrder(
        order_id=row['order_id'], show=row['show_id'], screen=row['screen'],
        release_id=row['release_id'], language=row['language'], beat=row['beat'],
        request_id=row['request_id'], frame=json.loads(row['frame']),
        languages=tuple(languages),
    )


class DispatchLedger:
    def __init__(self, store):
        self.store = store

    def initialize(self):
        with self.store.transaction() as db:
            db.execute('''
                CREATE TABLE IF NOT EXISTS dispatch_orders (
                    order_id TEXT PRIMARY KEY,
                    show_id TEXT NOT NULL,
                    screen TEXT NOT NULL,
                    release_id TEXT NOT NULL REFERENCES releases(release_id),
                    language TEXT NOT NULL,
                    beat INTEGER NOT NULL,
                    request_id TEXT NOT NULL,
                    frame TEXT NOT NULL,
                    UNIQUE (show_id, beat, screen),
                    UNIQUE (show_id, request_id, screen),
                    FOREIGN KEY (show_id, screen) REFERENCES show_screens(show_id, screen)
                )
            ''')
            columns = {row['name'] for row in db.execute('PRAGMA table_info(dispatch_orders)')}
            if 'languages' not in columns:
                db.execute("ALTER TABLE dispatch_orders ADD COLUMN languages TEXT NOT NULL DEFAULT '[]'")

    def record_beat(self, db, session, beat, request_id, frames):
        orders = tuple(DispatchOrder(
            order_id=f'd-{uuid4().hex}', show=session.show, screen=frame.screen,
            release_id=session.release_id, language=frame.language, beat=beat,
            request_id=request_id, frame=frame.payload(),
            languages=tuple(frame.languages),
        ) for frame in frames)
        db.executemany('''
            INSERT INTO dispatch_orders
              (order_id, show_id, screen, release_id, language, beat, request_id, frame,
               languages)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', ((
            order.order_id, order.show, order.screen, order.release_id, order.language,
            order.beat, order.request_id, json.dumps(order.frame, ensure_ascii=False),
            json.dumps(list(order.languages)),
        ) for order in orders))
        db.execute('UPDATE shows SET beat = ? WHERE show_id = ?', (beat, session.show))
        return orders

    def find_order(self, db, order_id):
        row = db.execute(
            'SELECT * FROM dispatch_orders WHERE order_id = ?', (order_id,)
        ).fetchone()
        return _read_order(row) if row is not None else None

    def find_request(self, db, show, request_id):
        rows = db.execute('''
            SELECT * FROM dispatch_orders WHERE show_id = ? AND request_id = ?
            ORDER BY screen
        ''', (show, request_id))
        return tuple(_read_order(row) for row in rows)

    def list_for_show(self, db, show):
        rows = db.execute('''
            SELECT * FROM dispatch_orders WHERE show_id = ? ORDER BY beat, screen
        ''', (show,))
        return tuple(_read_order(row) for row in rows)
