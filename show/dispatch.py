from intake.display_match import list_display_acceptances
from intake.reports import receive_screen_report
from screen.display import DisplayCommand
from screen.state import ScreenBlocked
from script.intake import LANGUAGES
from script.releases import read_release
from show.session import Problem, SCREEN_IDS
from show.timeline import build_screen_frames


def _normalize_languages(session, languages):
    if not session.pilot:
        if languages is not None:
            raise Problem(422, 'invalid_languages')
        return None
    if languages is None:
        raise Problem(422, 'languages_required')
    if not isinstance(languages, dict) or set(languages) != set(SCREEN_IDS):
        raise Problem(422, 'invalid_languages')
    normalized = {}
    for screen in SCREEN_IDS:
        selected = languages[screen]
        if not isinstance(selected, list):
            raise Problem(422, 'invalid_languages', screen=screen)
        if any(language not in LANGUAGES for language in selected):
            raise Problem(422, 'invalid_languages', screen=screen)
        if len(set(selected)) != len(selected):
            raise Problem(422, 'invalid_languages', screen=screen)
        normalized[screen] = tuple(sorted(selected))
    return normalized


def advance_show(store, catalog, ledger, transport, show, beat, request_id,
                 languages=None):
    if type(beat) is not int:
        raise Problem(422, 'invalid_beat')
    with store.transaction() as db:
        session = store.read_show(db, show)
        orders = ledger.find_request(db, show, request_id)
        if orders:
            if orders[0].beat != beat:
                raise Problem(409, 'advance_request_conflict')
            if languages is not None and session.pilot:
                selected = _normalize_languages(session, languages)
                recorded = {order.screen: tuple(sorted(order.languages)) for order in orders}
                if any(recorded[screen] != selected[screen] for screen in SCREEN_IDS):
                    raise Problem(409, 'advance_request_conflict')
        else:
            if session.review_id is not None:
                raise Problem(409, 'show_closed', review_id=session.review_id)
            if not session.ready:
                raise Problem(409, 'screens_not_ready', missing=sorted(
                    set(session.screens) - session.confirmed
                ))
            if beat != session.beat + 1:
                raise Problem(409, 'unexpected_beat', expected_beat=session.beat + 1)
            selected = _normalize_languages(session, languages)
            release = read_release(catalog, session.release_id, db=db)
            frames = build_screen_frames(session, release, beat, selected)
            orders = ledger.record_beat(db, session, beat, request_id, frames)
    return {
        'show': show, 'beat': beat, 'request_id': request_id,
        'orders': deliver_fixed_orders(store, ledger, transport, orders),
    }


def deliver_fixed_orders(store, ledger, transport, orders):
    with store.transaction(write=False) as db:
        accepted = list_display_acceptances(db, orders[0].show)
    statuses = {}
    for order in orders:
        receipt = accepted.get(order.order_id)
        if receipt is None:
            command = DisplayCommand(
                show=order.show, screen=order.screen, request_id=order.order_id,
                release_id=order.release_id, language=order.language,
                beat=order.beat, frame=order.frame, languages=order.languages,
            )
            try:
                reply = transport.display(command)
            except ScreenBlocked as error:
                statuses[order.screen] = {
                    'order': order.to_dict(),
                    'status': 'blocked',
                    'blocking_languages': error.blocking_languages(),
                    'receipt': None,
                }
                continue
            if reply is not None:
                receipt = receive_screen_report(
                    store, ledger, reply, show=order.show, screen=order.screen,
                    request_id=order.order_id, kind='display',
                )
        statuses[order.screen] = {
            'order': order.to_dict(),
            'status': 'pending' if receipt is None else 'accepted',
            'receipt': receipt.to_dict() if receipt is not None else None,
        }
    return statuses
