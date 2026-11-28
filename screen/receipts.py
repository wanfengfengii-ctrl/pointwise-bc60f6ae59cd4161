from dataclasses import asdict, dataclass
import json

from screen.state import ScreenConflict


class ReceiptConflict(ScreenConflict):
    pass


@dataclass(frozen=True)
class ScreenReceipt:
    receipt_id: str
    request_id: str
    kind: str
    show: str
    screen: str
    seq: int
    release_id: str
    language: str
    beat: int | None
    frame: dict

    def to_dict(self):
        return asdict(self)


@dataclass(frozen=True)
class ReceiptSnapshot:
    show: str
    screen: str
    through_seq: int
    receipts: tuple[ScreenReceipt, ...]


def _identity_json(identity):
    return json.dumps(identity, sort_keys=True, ensure_ascii=False)


def find_original_receipt(db, request_id, identity):
    row = db.execute('''
        SELECT identity, body FROM screen_receipts WHERE request_id = ?
    ''', (request_id,)).fetchone()
    if row is None:
        return None
    if row['identity'] != _identity_json(identity):
        raise ReceiptConflict('screen_request_conflict')
    return ScreenReceipt(**json.loads(row['body']))


def save_receipt(db, receipt, identity):
    db.execute('''
        INSERT INTO screen_receipts (request_id, receipt_id, show_id, seq, identity, body)
        VALUES (?, ?, ?, ?, ?, ?)
    ''', (
        receipt.request_id, receipt.receipt_id, receipt.show, receipt.seq,
        _identity_json(identity), json.dumps(receipt.to_dict(), ensure_ascii=False),
    ))


def get_receipt(store, request_id):
    with store.transaction(write=False) as db:
        row = db.execute('SELECT body FROM screen_receipts WHERE request_id = ?',
                         (request_id,)).fetchone()
        return ScreenReceipt(**json.loads(row['body'])) if row is not None else None


def read_receipt_snapshot(store, show):
    with store.transaction(write=False) as db:
        state = store.read_screen(db, show, required=False)
        if state is None:
            return None
        through_seq = state['seq']
        rows = db.execute('''
            SELECT body FROM screen_receipts WHERE show_id = ? AND seq <= ? ORDER BY seq
        ''', (show, through_seq))
        receipts = tuple(ScreenReceipt(**json.loads(row['body'])) for row in rows)
    return ReceiptSnapshot(show, store.screen, through_seq, receipts)
