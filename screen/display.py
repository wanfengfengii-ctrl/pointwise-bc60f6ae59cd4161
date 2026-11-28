from dataclasses import asdict, dataclass
from uuid import uuid4

from screen.receipts import ScreenReceipt, find_original_receipt, save_receipt
from screen.state import ScreenConflict, empty_frame


@dataclass(frozen=True)
class DisplayCommand:
    show: str
    screen: str
    request_id: str
    release_id: str
    language: str
    beat: int
    frame: dict


def _check_frame(command, installed):
    if set(command.frame) != {'text', 'source'}:
        raise ScreenConflict('invalid_frame')
    if command.frame == empty_frame():
        return
    source = command.frame['source']
    if not isinstance(source, dict):
        raise ScreenConflict('frame_source_mismatch')
    card = next((card for card in installed['cards']
                 if card['card_id'] == source.get('card_id')), None)
    if card is None:
        raise ScreenConflict('frame_source_mismatch')
    expected_source = {
        'release_id': command.release_id, 'language': command.language,
        'card_id': card['card_id'], 'segment_id': card['segment_id'],
    }
    if (source != expected_source or command.frame['text'] != card['text']
            or not card['start'] <= command.beat < card['end']):
        raise ScreenConflict('frame_source_mismatch')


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
        _check_frame(command, installed)
        seq = store.set_frame(db, command.show, command.frame)
        receipt = ScreenReceipt(
            receipt_id=f'rc-{uuid4().hex}', request_id=command.request_id,
            kind='display', show=command.show, screen=store.screen, seq=seq,
            release_id=command.release_id, language=command.language,
            beat=command.beat, frame=command.frame,
        )
        save_receipt(db, receipt, identity)
    return receipt
