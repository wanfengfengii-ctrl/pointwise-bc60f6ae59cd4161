from dataclasses import dataclass

from script.intake import LANGUAGES
from screen.state import empty_column


@dataclass(frozen=True)
class ScreenFrame:
    screen: str
    language: str
    frame: dict
    languages: tuple = ()

    def payload(self):
        return self.frame


def _column_for(release, language, beat):
    card = release.table.card_at(language, beat)
    if card is None:
        return empty_column()
    return {
        'text': card.text,
        'source': {
            'release_id': release.release_id, 'language': language,
            'card_id': card.card_id, 'segment_id': card.segment_id,
        },
    }


def _single_frame(release, language, beat):
    card = release.table.card_at(language, beat)
    if card is None:
        return {'text': None, 'source': None}
    return {
        'text': card.text,
        'source': {
            'release_id': release.release_id, 'language': language,
            'card_id': card.card_id, 'segment_id': card.segment_id,
        },
    }


def build_screen_frames(session, release, beat, languages=None):
    frames = []
    for screen, language in session.screens.items():
        if language == 'both':
            selected = tuple(languages.get(screen, ())) if languages else ()
            frame = {lang: _column_for(release, lang, beat) if lang in selected
                     else empty_column() for lang in LANGUAGES}
            frames.append(ScreenFrame(screen, 'both', frame, tuple(sorted(selected))))
        else:
            frames.append(ScreenFrame(screen, language, _single_frame(release, language, beat)))
    return tuple(frames)
