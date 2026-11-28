from dataclasses import dataclass


@dataclass(frozen=True)
class ScreenFrame:
    screen: str
    language: str
    text: str | None
    source: dict | None

    def payload(self):
        return {'text': self.text, 'source': self.source}


def build_screen_frames(session, release, beat):
    frames = []
    for screen, language in session.screens.items():
        card = release.table.card_at(language, beat)
        if card is None:
            frames.append(ScreenFrame(screen, language, None, None))
            continue
        source = {
            'release_id': release.release_id, 'language': language,
            'card_id': card.card_id, 'segment_id': card.segment_id,
        }
        frames.append(ScreenFrame(screen, language, card.text, source))
    return tuple(frames)
