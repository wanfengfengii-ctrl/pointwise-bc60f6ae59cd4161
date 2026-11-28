from dataclasses import dataclass

from screen.state import ScreenConflict


@dataclass(frozen=True)
class LoadAck:
    show: str
    screen: str
    release_id: str
    language: str


def load_screen(store, requested, cards):
    if requested.screen != store.screen:
        raise ScreenConflict('load_screen_mismatch')
    if not cards or any(card['language'] != requested.language for card in cards):
        raise ScreenConflict('load_card_language_mismatch')
    with store.transaction() as db:
        store.save_install(db, requested.show, requested.release_id, requested.language, cards)
    return LoadAck(requested.show, store.screen, requested.release_id, requested.language)
