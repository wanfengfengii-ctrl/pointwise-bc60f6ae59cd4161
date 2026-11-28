from dataclasses import asdict, dataclass

from script.alignment import CueTable, compile_cue_table
from script.intake import LANGUAGES, parse_release_input
from script.segments import CaptionCard, build_language_cards


@dataclass(frozen=True)
class FrozenRelease:
    release_id: str
    table: CueTable

    def to_dict(self):
        return {'release_id': self.release_id, 'cards': _encode_cards(self.table)}


def _encode_cards(table):
    return {
        language: [asdict(card) for card in table.cards[language]]
        for language in LANGUAGES
    }


def freeze_release(catalog, payload):
    segments = parse_release_input(payload)
    table = compile_cue_table(build_language_cards(segments))
    release_id = catalog.add(_encode_cards(table))
    return FrozenRelease(release_id, table)


def read_release(catalog, release_id, *, db=None):
    rows = catalog.get(release_id, db=db)
    if rows is None:
        return None
    cards = tuple(
        CaptionCard(**row) for language in LANGUAGES for row in rows[language]
    )
    return FrozenRelease(release_id, compile_cue_table(cards))
