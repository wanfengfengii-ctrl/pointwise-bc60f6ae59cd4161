import json
import sqlite3

from screen.receipts import ScreenReceipt
from screen.state import is_empty_column, is_split_frame
from show.session import Problem


def initialize_blank_acceptance(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS blank_acceptances (
            receipt_id TEXT PRIMARY KEY,
            show_id TEXT NOT NULL,
            screen TEXT NOT NULL,
            seq INTEGER NOT NULL,
            body TEXT NOT NULL,
            UNIQUE (show_id, screen, seq),
            FOREIGN KEY (show_id, screen) REFERENCES show_screens(show_id, screen)
        )
    ''')


def _blank_frame_ok(frame):
    if is_split_frame(frame):
        return all(is_empty_column(column) for column in frame.values())
    return is_empty_column(frame)


def accept_blank_receipt(db, session, receipt):
    if (receipt.kind != 'blank' or receipt.show != session.show
            or session.screens.get(receipt.screen) != receipt.language
            or receipt.release_id != session.release_id
            or receipt.beat is not None or not _blank_frame_ok(receipt.frame)):
        raise Problem(409, 'blank_report_mismatch', request_id=receipt.request_id)
    existing = db.execute(
        'SELECT body FROM blank_acceptances WHERE receipt_id = ?', (receipt.receipt_id,)
    ).fetchone()
    if existing is not None:
        original = ScreenReceipt(**json.loads(existing['body']))
        if original != receipt:
            raise Problem(409, 'blank_receipt_conflict', request_id=receipt.request_id)
        return original
    try:
        db.execute('''
            INSERT INTO blank_acceptances (receipt_id, show_id, screen, seq, body)
            VALUES (?, ?, ?, ?, ?)
        ''', (receipt.receipt_id, receipt.show, receipt.screen, receipt.seq,
              json.dumps(receipt.to_dict(), ensure_ascii=False)))
    except sqlite3.IntegrityError as error:
        raise Problem(409, 'blank_receipt_conflict', request_id=receipt.request_id) from error
    return receipt


def list_blank_acceptances(db, show):
    rows = db.execute('''
        SELECT body FROM blank_acceptances WHERE show_id = ? ORDER BY screen, seq
    ''', (show,))
    return tuple(ScreenReceipt(**json.loads(row['body'])) for row in rows)
