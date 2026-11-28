import json

from show.session import Problem


class ReviewStore:
    def __init__(self, store):
        self.store = store

    def initialize(self):
        with self.store.transaction() as db:
            db.execute('''
                CREATE TABLE IF NOT EXISTS reviews (
                    review_id TEXT PRIMARY KEY,
                    show_id TEXT NOT NULL UNIQUE REFERENCES shows(show_id),
                    body TEXT NOT NULL
                )
            ''')

    def insert_snapshot(self, db, snapshot):
        db.execute('INSERT INTO reviews (review_id, show_id, body) VALUES (?, ?, ?)', (
            snapshot['review_id'], snapshot['show'], json.dumps(snapshot, ensure_ascii=False),
        ))

    def find_by_show(self, db, show):
        row = db.execute('SELECT body FROM reviews WHERE show_id = ?', (show,)).fetchone()
        return json.loads(row['body']) if row is not None else None

    def get_by_id(self, db, review_id):
        row = db.execute('SELECT body FROM reviews WHERE review_id = ?', (review_id,)).fetchone()
        return json.loads(row['body']) if row is not None else None


def read_review(store, reviews, review_id):
    with store.transaction(write=False) as db:
        review = reviews.get_by_id(db, review_id)
    if review is None:
        raise Problem(404, 'review_not_found', review_id=review_id)
    return review
