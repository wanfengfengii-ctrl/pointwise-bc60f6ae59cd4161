from dataclasses import dataclass

from intake.display_match import find_pending_orders


@dataclass(frozen=True)
class CloseReadiness:
    missing_screens: tuple[str, ...]
    pending: tuple[str, ...]

    @property
    def ready(self):
        return not self.missing_screens and not self.pending


def check_close_readiness(db, ledger, session):
    pending = find_pending_orders(db, ledger, session.show)
    return CloseReadiness(
        missing_screens=tuple(sorted(set(session.screens) - session.confirmed)),
        pending=tuple(order.order_id for order in pending),
    )
