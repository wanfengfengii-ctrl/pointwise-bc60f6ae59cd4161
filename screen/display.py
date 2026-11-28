from dataclasses import asdict, dataclass
from uuid import uuid4

from screen.receipts import ScreenReceipt, find_original_receipt, save_receipt
from screen.state import (
    LANGUAGES, ScreenBlocked, ScreenConflict, column_displayed, is_split_frame,
)


@dataclass(frozen=True)
class DisplayCommand:
    show: str
    screen: str
    request_id: str
    release_id: str
    language: str
    beat: int
    frame: dict
    languages: tuple = ()


def _column_empty(column):
    return column == {'text': None, 'source': None}


def _check_source_column(release_id, language, beat, cards, column):
    if not isinstance(column, dict) or set(column) != {'text', 'source'}:
        raise ScreenConflict('invalid_frame')
    if _column_empty(column):
        return
    source = column['source']
    if not isinstance(source, dict):
        raise ScreenConflict('frame_source_mismatch')
    card = next((row for row in cards if row['card_id'] == source.get('card_id')), None)
    if card is None:
        raise ScreenConflict('frame_source_mismatch')
    expected = {
        'release_id': release_id, 'language': language,
        'card_id': card['card_id'], 'segment_id': card['segment_id'],
    }
    if (source != expected or column['text'] != card['text']
            or not card['start'] <= beat < card['end']):
        raise ScreenConflict('frame_source_mismatch')


def _check_frame(command, installed):
    frame = command.frame
    if installed['language'] == 'both':
        if not is_split_frame(frame):
            raise ScreenConflict('invalid_frame')
        for language in LANGUAGES:
            column = frame[language]
            if not _column_empty(column) and language not in command.languages:
                raise ScreenConflict('frame_source_mismatch')
            _check_source_column(command.release_id, language, command.beat,
                                 installed['cards'][language], column)
        return
    if set(frame) != {'text', 'source'}:
        raise ScreenConflict('invalid_frame')
    _check_source_column(command.release_id, command.language, command.beat,
                         installed['cards'][command.language], frame)


def _displayed(command, installed):
    frame = command.frame
    if installed['language'] == 'both':
        return {language for language in LANGUAGES if column_displayed(frame[language])}
    return {command.language} if column_displayed(frame) else set()


def _updated_origins(installed, command, receipt):
    origins = dict(installed['origins'])
    if installed['language'] == 'both':
        for language in LANGUAGES:
            column = command.frame[language]
            if _column_empty(column):
                origins.pop(language, None)
                continue
            origins[language] = {
                'request_id': receipt.request_id, 'receipt_id': receipt.receipt_id,
                'seq': receipt.seq, 'source': column['source'],
                'text': column['text'], 'beat': command.beat,
            }
    elif _column_empty(command.frame):
        origins.pop(command.language, None)
    else:
        origins[command.language] = {
            'request_id': receipt.request_id, 'receipt_id': receipt.receipt_id,
            'seq': receipt.seq, 'source': command.frame['source'],
            'text': command.frame['text'], 'beat': command.beat,
        }
    return origins


def apply_display(store, command):
    identity = {'kind': 'display', **asdict(command)}
    with store.transaction() as db:
        existing = find_original_receipt(db, command.request_id, identity)
        if existing is not None:
            return existing
        installed = store.read_screen(db, command.show)
        if (command.screen, command.release_id, command.language) != (
            store.screen, installed['release_id'], installed['language']
        ):
            raise ScreenConflict('display_binding_mismatch')
        missing = set(installed['obligations']) - _displayed(command, installed)
        if missing:
            raise ScreenBlocked(missing)
        _check_frame(command, installed)
        seq = store.set_frame(db, command.show, command.frame)
        receipt = ScreenReceipt(
            receipt_id=f'rc-{uuid4().hex}', request_id=command.request_id,
            kind='display', show=command.show, screen=store.screen, seq=seq,
            release_id=command.release_id, language=command.language,
            beat=command.beat, frame=command.frame,
        )
        save_receipt(db, receipt, identity)
        store.save_origins(db, command.show, _updated_origins(installed, command, receipt))
    return receipt
