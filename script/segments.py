from dataclasses import dataclass

from script.intake import InvalidRelease, LANGUAGES


@dataclass(frozen=True)
class CaptionCard:
    card_id: str
    language: str
    segment_id: str
    text: str
    start: int
    end: int


def build_language_cards(segments):
    cards = []
    for language in LANGUAGES:
        ordered = sorted(
            (segment for segment in segments if segment.language == language),
            key=lambda segment: segment.start,
        )
        previous = None
        for position, segment in enumerate(ordered, start=1):
            if segment.start >= segment.end:
                raise InvalidRelease(f'invalid window for {language} {segment.segment_id}')
            if previous is not None and segment.start < previous.end:
                raise InvalidRelease(
                    f'overlap in {language}: {previous.segment_id}, {segment.segment_id}'
                )
            cards.append(CaptionCard(
                card_id=f'{language}-{position}', language=language,
                segment_id=segment.segment_id, text=segment.text,
                start=segment.start, end=segment.end,
            ))
            previous = segment
    return tuple(cards)
