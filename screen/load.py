from dataclasses import dataclass

from screen.state import ScreenConflict, frame_languages


@dataclass(frozen=True)
class LoadAck:
    show: str
    screen: str
    release_id: str
    language: str


def load_screen(store, requested, cards):
    if requested.screen != store.screen:
        raise ScreenConflict('load_screen_mismatch')
    languages = frame_languages(requested.language)
    if isinstance(cards, dict):
        if set(cards) != set(languages):
            raise ScreenConflict('load_card_language_mismatch')
        for language, group in cards.items():
            if not group or any(card['language'] != language for card in group):
                raise ScreenConflict('load_card_language_mismatch')
    else:
        if len(languages) != 1 or not cards:
            raise ScreenConflict('load_card_language_mismatch')
        if any(card['language'] != languages[0] for card in cards):
            raise ScreenConflict('load_card_language_mismatch')
    with store.transaction() as db:
        store.save_install(db, requested.show, requested.release_id, requested.language, cards)
    return LoadAck(requested.show, store.screen, requested.release_id, requested.language)
