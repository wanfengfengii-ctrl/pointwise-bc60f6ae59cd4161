from bisect import bisect_right
from dataclasses import dataclass

from script.intake import LANGUAGES
from script.segments import CaptionCard


@dataclass(frozen=True)
class CueTable:
    cards: dict[str, tuple[CaptionCard, ...]]
    starts: dict[str, tuple[int, ...]]

    def card_at(self, language, beat):
        cards = self.cards[language]
        index = bisect_right(self.starts[language], beat) - 1
        if index >= 0 and beat < cards[index].end:
            return cards[index]
        return None


def compile_cue_table(cards):
    by_language = {
        language: tuple(card for card in cards if card.language == language)
        for language in LANGUAGES
    }
    starts = {
        language: tuple(card.start for card in group)
        for language, group in by_language.items()
    }
    return CueTable(by_language, starts)
