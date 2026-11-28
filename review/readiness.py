from dataclasses import dataclass

from intake.display_match import find_pending_orders


@dataclass(frozen=True)
class CloseReadiness:
    missing_screens: tuple[str, ...]
    pending: tuple[str, ...]
    pending_handoffs: tuple[str, ...] = ()

    @property
    def ready(self):
        return not self.missing_screens and not self.pending and not self.pending_handoffs


def check_close_readiness(db, ledger, session, store=None):
    pending = find_pending_orders(db, ledger, session.show)
    handoffs = ()
    if store is not None:
        handoffs = tuple(item['request_id'] for item in store.pending_handoffs(db, session.show))
    return CloseReadiness(
        missing_screens=tuple(sorted(set(session.screens) - session.confirmed)),
        pending=tuple(order.order_id for order in pending),
        pending_handoffs=handoffs,
    )
