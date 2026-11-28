import json
import sqlite3

from screen.receipts import ScreenReceipt
from show.session import Problem


def initialize_display_acceptance(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS display_acceptances (
            order_id TEXT PRIMARY KEY REFERENCES dispatch_orders(order_id),
            show_id TEXT NOT NULL,
            screen TEXT NOT NULL,
            seq INTEGER NOT NULL,
            receipt_id TEXT NOT NULL UNIQUE,
            body TEXT NOT NULL,
            UNIQUE (show_id, screen, seq)
        )
    ''')


def accept_display_receipt(db, ledger, receipt):
    order = ledger.find_order(db, receipt.request_id)
    if order is None or (
        receipt.show, receipt.screen, receipt.release_id, receipt.language,
        receipt.beat, receipt.frame,
    ) != (order.show, order.screen, order.release_id, order.language,
          order.beat, order.frame):
        raise Problem(409, 'display_report_mismatch', request_id=receipt.request_id)
    existing = db.execute(
        'SELECT body FROM display_acceptances WHERE order_id = ?', (order.order_id,)
    ).fetchone()
    if existing is not None:
        original = ScreenReceipt(**json.loads(existing['body']))
        if original != receipt:
            raise Problem(409, 'display_receipt_conflict', request_id=receipt.request_id)
        return original
    try:
        db.execute('''
            INSERT INTO display_acceptances (order_id, show_id, screen, seq, receipt_id, body)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (order.order_id, receipt.show, receipt.screen, receipt.seq,
              receipt.receipt_id, json.dumps(receipt.to_dict(), ensure_ascii=False)))
    except sqlite3.IntegrityError as error:
        raise Problem(409, 'display_receipt_conflict', request_id=receipt.request_id) from error
    return receipt


def list_display_acceptances(db, show):
    rows = db.execute('''
        SELECT order_id, body FROM display_acceptances WHERE show_id = ? ORDER BY screen, seq
    ''', (show,))
    return {row['order_id']: ScreenReceipt(**json.loads(row['body'])) for row in rows}


def find_pending_orders(db, ledger, show):
    accepted = list_display_acceptances(db, show)
    return tuple(order for order in ledger.list_for_show(db, show)
                 if order.order_id not in accepted)
