from dataclasses import asdict

from screen.load import LoadAck
from script.intake import LANGUAGES, SCREEN_LANGUAGES
from script.releases import read_release
from show.session import Problem, SCREEN_IDS


def confirm_screen_load(store, expected, acknowledgement):
    if acknowledgement != expected:
        raise Problem(409, 'load_ack_mismatch', screen=expected.screen)
    with store.transaction() as db:
        session = store.read_show(db, expected.show)
        if (session.release_id != expected.release_id
                or session.screens.get(expected.screen) != expected.language):
            raise Problem(409, 'load_ack_mismatch', screen=expected.screen)
        store.save_load_ack(db, expected.show, expected.screen)


def _cards_for(release, language):
    if language == 'both':
        return {lang: [asdict(card) for card in release.table.cards[lang]]
                for lang in LANGUAGES}
    return [asdict(card) for card in release.table.cards[language]]


def install_show(store, catalog, transport, show, release_id, screens, request_id):
    if not isinstance(screens, dict) or set(screens) != set(SCREEN_IDS):
        raise Problem(422, 'invalid_screen_configuration')
    if any(language not in SCREEN_LANGUAGES for language in screens.values()):
        raise Problem(422, 'invalid_screen_language')
    with store.transaction() as db:
        release = read_release(catalog, release_id, db=db)
        if release is None:
            raise Problem(404, 'release_not_found', release_id=release_id)
        session = store.bind_show(db, show, release_id, screens, request_id)

    for screen, language in session.screens.items():
        if screen in session.confirmed:
            continue
        expected = LoadAck(show, screen, release_id, language)
        acknowledgement = transport.load(expected, _cards_for(release, language))
        if acknowledgement is not None:
            confirm_screen_load(store, expected, acknowledgement)

    with store.transaction(write=False) as db:
        session = store.read_show(db, show)
    return {
        'show': show, 'release_id': session.release_id,
        'request_id': session.load_request_id, 'ready': session.ready,
        'screens': {
            screen: {'language': language, 'confirmed': screen in session.confirmed}
            for screen, language in session.screens.items()
        },
    }
