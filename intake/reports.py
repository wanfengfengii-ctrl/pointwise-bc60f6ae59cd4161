from intake.blank_match import accept_blank_receipt
from intake.display_match import accept_display_receipt
from show.session import Problem


def receive_screen_report(store, ledger, receipt, *, show, screen, request_id, kind=None):
    if ((receipt.show, receipt.screen, receipt.request_id) != (show, screen, request_id)
            or (kind is not None and receipt.kind != kind)
            or type(receipt.seq) is not int or receipt.seq < 1):
        raise Problem(409, 'report_route_mismatch', request_id=request_id)
    with store.transaction() as db:
        session = store.read_show(db, show)
        if session.screens.get(screen) != receipt.language or session.release_id != receipt.release_id:
            raise Problem(409, 'report_binding_mismatch', request_id=request_id)
        if receipt.kind == 'display':
            return accept_display_receipt(db, ledger, receipt)
        if receipt.kind == 'blank':
            return accept_blank_receipt(db, session, receipt)
        raise Problem(409, 'invalid_receipt_kind', request_id=request_id)
