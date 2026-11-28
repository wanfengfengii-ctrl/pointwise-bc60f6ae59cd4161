from intake.display_match import find_pending_orders
from screen.state import ProtectionNotDisplayed, displayed_languages
from script.intake import LANGUAGES
from show.session import Problem, SCREEN_IDS


def _protection_result(session, owners):
    return {'show': session.show, 'owners': dict(owners)}


def _undisplayed_languages(transport, show, owners):
    missing = []
    for language, screen in owners.items():
        inspection = transport.inspect(screen, show)
        if inspection is None or language not in displayed_languages(inspection['frame']):
            missing.append(language)
    return missing


def _apply_initial_obligations(transport, show, owners):
    """Idempotently ensure each *current* owning screen carries its obligation."""
    for language, screen in owners.items():
        try:
            transport.protect({
                'screen': screen, 'show': show, 'op_id': f'protect-init:{language}',
                'language': language, 'epoch': 1, 'handoff': None,
            })
        except ProtectionNotDisplayed:
            # The screen may no longer show the language; a later replacement is
            # still judged against that screen's own stored obligation.
            continue


def _reconcile_obligations(transport, show, owners):
    """Re-assert obligations for the present owner map (after a restart)."""
    for language, entry in owners.items():
        try:
            transport.protect({
                'screen': entry['owner'], 'show': show,
                'op_id': f'protect-sync:{language}:{entry["epoch"]}',
                'language': language, 'epoch': entry['epoch'], 'handoff': None,
            })
        except ProtectionNotDisplayed:
            continue


def enable_protection(store, ledger, transport, show, owners):
    if not isinstance(owners, dict) or set(owners) != set(LANGUAGES):
        raise Problem(422, 'invalid_owners')
    if any(screen not in SCREEN_IDS for screen in owners.values()):
        raise Problem(422, 'invalid_owners')

    with store.transaction() as db:
        session = store.read_show(db, show)
        if session.protected:
            if session.protection_initial != owners:
                raise Problem(409, 'protection_conflict', show=show)
            current = store.read_owners(db, show)
    if session.protected:
        _reconcile_obligations(transport, show, current)
        return _protection_result(session, owners)

    with store.transaction() as db:
        session = store.read_show(db, show)
        if session.protected:
            raise Problem(409, 'protection_conflict', show=show)
        if not session.pilot:
            raise Problem(409, 'protection_not_available', show=show)
        if not session.ready:
            raise Problem(409, 'screens_not_ready', missing=sorted(
                set(session.screens) - session.confirmed
            ))
        pending = find_pending_orders(db, ledger, show)
        if pending:
            raise Problem(409, 'dispatch_in_flight',
                          pending=[order.order_id for order in pending])
        missing = _undisplayed_languages(transport, show, owners)
        if missing:
            raise Problem(409, 'protection_language_not_displayed', languages=missing)
        store.enable_protection(db, show, owners)

    _apply_initial_obligations(transport, show, owners)
    with store.transaction(write=False) as db:
        session = store.read_show(db, show)
    return _protection_result(session, owners)
