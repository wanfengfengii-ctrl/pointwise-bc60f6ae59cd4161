from uuid import uuid4

from screen.receipts import ScreenReceipt, find_original_receipt, save_receipt
from screen.state import ScreenBlocked, empty_frame_for


def blank_screen(store, show, request_id):
    identity = {'kind': 'blank', 'show': show, 'screen': store.screen}
    with store.transaction() as db:
        existing = find_original_receipt(db, request_id, identity)
        if existing is not None:
            return existing
        installed = store.read_screen(db, show)
        if installed['obligations']:
            raise ScreenBlocked(installed['obligations'].keys())
        frame = empty_frame_for(installed['language'])
        seq = store.set_frame(db, show, frame)
        receipt = ScreenReceipt(
            receipt_id=f'rc-{uuid4().hex}', request_id=request_id, kind='blank',
            show=show, screen=store.screen, seq=seq,
            release_id=installed['release_id'], language=installed['language'],
            beat=None, frame=frame,
        )
        save_receipt(db, receipt, identity)
        store.save_origins(db, show, {})
    return receipt
