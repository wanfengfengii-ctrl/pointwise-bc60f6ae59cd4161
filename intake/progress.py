from intake.blank_match import list_blank_acceptances
from intake.display_match import list_display_acceptances


def read_progress(store, ledger, show):
    with store.transaction(write=False) as db:
        session = store.read_show(db, show)
        orders = ledger.list_for_show(db, show)
        accepted = list_display_acceptances(db, show)
        blanks = list_blank_acceptances(db, show)
        owners = store.read_owners(db, show)
        handoffs = store.pending_handoffs(db, show)
    screens = {
        screen: {'language': language, 'confirmed': screen in session.confirmed,
                 'display': [], 'blank': [], 'pending': []}
        for screen, language in session.screens.items()
    }
    for order in orders:
        if order.order_id not in accepted:
            screens[order.screen]['pending'].append(order.to_dict())
    for receipt in accepted.values():
        screens[receipt.screen]['display'].append(receipt.to_dict())
    for receipt in blanks:
        screens[receipt.screen]['blank'].append(receipt.to_dict())
    return {
        'show': show, 'release_id': session.release_id, 'beat': session.beat,
        'ready': session.ready, 'review_id': session.review_id,
        'protected': session.protected,
        'owners': {language: entry['owner'] for language, entry in owners.items()},
        'pending_handoffs': [item['request_id'] for item in handoffs],
        'screens': screens,
    }
