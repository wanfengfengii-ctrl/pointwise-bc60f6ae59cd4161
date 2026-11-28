from uuid import uuid4

from intake.blank_match import accept_blank_receipt
from intake.display_match import list_display_acceptances
from review.provenance import build_review_entry
from review.readiness import check_close_readiness
from script.releases import read_release
from show.handoff import handoff_receipt
from show.session import Problem


def _capture_screen(db, session, screen, transport, release, accepted):
    snapshot = transport.snapshot(screen, session.show)
    if snapshot is None:
        raise Problem(409, 'screen_snapshot_unavailable', screen=screen)
    if ((snapshot.show, snapshot.screen) != (session.show, screen)
            or snapshot.through_seq != len(snapshot.receipts)):
        raise Problem(409, 'screen_snapshot_mismatch', screen=screen)
    expected = {order_id for order_id, receipt in accepted.items() if receipt.screen == screen}
    entries = []
    for seq, receipt in enumerate(snapshot.receipts, start=1):
        if (receipt.seq, receipt.show, receipt.screen) != (seq, session.show, screen):
            raise Problem(409, 'screen_snapshot_mismatch', screen=screen)
        if receipt.kind == 'display':
            if receipt.request_id not in expected or accepted[receipt.request_id] != receipt:
                raise Problem(409, 'screen_snapshot_mismatch', screen=screen)
            expected.remove(receipt.request_id)
        elif receipt.kind == 'blank':
            accept_blank_receipt(db, session, receipt)
        else:
            raise Problem(409, 'invalid_receipt_kind', request_id=receipt.request_id)
        entries.append(build_review_entry(release, receipt))
    if expected:
        raise Problem(409, 'screen_snapshot_mismatch', screen=screen, missing=sorted(expected))
    return {'through_seq': snapshot.through_seq, 'events': entries}


def close_show(store, catalog, ledger, reviews, transport, show, request_id):
    with store.transaction() as db:
        session = store.read_show(db, show)
        original = reviews.find_by_show(db, show)
        if original is not None:
            return {'show': show, 'review_id': original['review_id']}
        readiness = check_close_readiness(db, ledger, session, store)
        if not readiness.ready:
            raise Problem(409, 'close_not_ready', pending=list(readiness.pending),
                          missing_screens=list(readiness.missing_screens),
                          pending_handoffs=list(readiness.pending_handoffs))
        release = read_release(catalog, session.release_id, db=db)
        accepted = list_display_acceptances(db, show)
        screens = {
            screen: _capture_screen(db, session, screen, transport, release, accepted)
            for screen in session.screens
        }
        review_id = f'rev-{uuid4().hex}'
        snapshot = {
            'review_id': review_id, 'show': show, 'release_id': session.release_id,
            'close_request_id': request_id, 'last_beat': session.beat,
            'screens': screens,
        }
        if session.pilot:
            snapshot['handoffs'] = [handoff_receipt(item)
                                    for item in store.done_handoffs(db, show)]
        reviews.insert_snapshot(db, snapshot)
        store.set_closed(db, show, review_id)
    return {'show': show, 'review_id': review_id}
