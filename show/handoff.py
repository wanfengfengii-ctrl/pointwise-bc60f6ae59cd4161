"""Show-side handoff coordination for the caption pilot.

The floor manager records each handoff request and drives two idempotent screen
operations: the target *takes over* protection for the language (only while it is
already showing it), then the source *releases* the obligation it holds.  A
handoff stays ``pending`` until both are verified; ``done`` carries a fixed
receipt; ``rejected`` records a request that could not be honoured.
"""

from uuid import uuid4

from screen.state import ProtectionNotDisplayed
from script.intake import LANGUAGES
from show.session import Problem, SCREEN_IDS


def handoff_receipt(handoff):
    return {
        'receipt_id': handoff['receipt_id'], 'show': handoff['show_id'],
        'release_id': handoff['release_id'], 'request_id': handoff['request_id'],
        'language': handoff['language'], 'from_screen': handoff['from_screen'],
        'to_screen': handoff['to_screen'],
        'target_request_id': handoff['target_request_id'],
        'target_receipt_id': handoff['target_receipt_id'],
    }


def handoff_payload(handoff):
    status = handoff['status']
    payload = {
        'show': handoff['show_id'], 'request_id': handoff['request_id'],
        'language': handoff['language'], 'from_screen': handoff['from_screen'],
        'to_screen': handoff['to_screen'], 'status': status,
    }
    if status == 'done':
        payload['receipt'] = handoff_receipt(handoff)
    return payload


def read_handoff_status(store, show, request_id):
    with store.transaction(write=False) as db:
        store.read_show(db, show)
        handoff = store.read_handoff(db, show, request_id)
    if handoff is None:
        raise Problem(404, 'handoff_not_found', request_id=request_id)
    return handoff_payload(handoff)


def request_handoff(store, transport, show, request_id, language, from_screen, to_screen):
    if language not in LANGUAGES:
        raise Problem(422, 'invalid_language')
    if from_screen not in SCREEN_IDS:
        raise Problem(422, 'invalid_screen', field='from_screen')
    if to_screen not in SCREEN_IDS:
        raise Problem(422, 'invalid_screen', field='to_screen')

    with store.transaction() as db:
        session = store.read_show(db, show)
        existing = store.read_handoff(db, show, request_id)
        if existing is not None:
            if (existing['language'], existing['from_screen'], existing['to_screen']) != (
                language, from_screen, to_screen
            ):
                raise Problem(409, 'handoff_request_conflict', request_id=request_id)
            if existing['status'] != 'pending':
                return handoff_payload(existing)
            handoff = existing
        else:
            if from_screen == to_screen:
                raise Problem(422, 'invalid_screen', field='to_screen')
            if session.review_id is not None:
                raise Problem(409, 'show_closed', review_id=session.review_id)
            if not session.protected:
                raise Problem(409, 'protection_not_enabled', show=show)
            busy = store.find_pending_handoff(db, show, language)
            if busy is not None:
                raise Problem(409, 'handoff_in_progress', language=language,
                              request_id=busy['request_id'])
            owner = store.read_owners(db, show).get(language)
            if owner is None or owner['owner'] != from_screen:
                handoff = store.insert_handoff(
                    db, show, request_id, language, from_screen, to_screen,
                    status='rejected', release_id=session.release_id,
                )
                return handoff_payload(handoff)
            handoff = store.insert_handoff(
                db, show, request_id, language, from_screen, to_screen,
                status='pending', from_epoch=owner['epoch'],
                target_epoch=owner['epoch'] + 1,
                target_op_id=f'{request_id}:target',
                release_op_id=f'{request_id}:release',
                release_id=session.release_id,
            )
    return _attempt(store, transport, show, handoff)


def _attempt(store, transport, show, handoff):
    request_id = handoff['request_id']
    language = handoff['language']

    try:
        target_result = transport.protect({
            'screen': handoff['to_screen'], 'show': show,
            'op_id': handoff['target_op_id'], 'language': language,
            'epoch': handoff['target_epoch'], 'handoff': request_id,
        })
    except ProtectionNotDisplayed:
        return handoff_payload(handoff)
    if target_result is None:
        return handoff_payload(handoff)

    with store.transaction() as db:
        store.update_handoff(
            db, show, request_id,
            target_request_id=target_result['target_request_id'],
            target_receipt_id=target_result['target_receipt_id'],
        )
        handoff = store.read_handoff(db, show, request_id)

    release_result = transport.release({
        'screen': handoff['from_screen'], 'show': show,
        'op_id': handoff['release_op_id'], 'language': language,
        'epoch': handoff['from_epoch'],
    })
    if release_result is None:
        return handoff_payload(handoff)

    with store.transaction() as db:
        store.save_owner(db, show, language, handoff['to_screen'], handoff['target_epoch'])
        seq = store.next_handoff_seq(db, show)
        store.update_handoff(
            db, show, request_id, status='done',
            receipt_id=f'hf-{uuid4().hex}', done_seq=seq,
        )
        handoff = store.read_handoff(db, show, request_id)
    return handoff_payload(handoff)
