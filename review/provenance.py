from screen.state import empty_frame
from show.session import Problem


def resolve_source_card(release, receipt):
    source = receipt.frame['source']
    if source is None:
        if receipt.frame != empty_frame():
            raise Problem(409, 'review_source_mismatch', receipt_id=receipt.receipt_id)
        return None
    if receipt.kind != 'display' or receipt.release_id != release.release_id:
        raise Problem(409, 'review_source_mismatch', receipt_id=receipt.receipt_id)
    card = release.table.card_at(receipt.language, receipt.beat)
    if card is None:
        raise Problem(409, 'review_source_mismatch', receipt_id=receipt.receipt_id)
    expected = {
        'release_id': release.release_id, 'language': card.language,
        'card_id': card.card_id, 'segment_id': card.segment_id,
    }
    if source != expected or receipt.frame['text'] != card.text:
        raise Problem(409, 'review_source_mismatch', receipt_id=receipt.receipt_id)
    return card


def build_review_entry(release, receipt):
    card = resolve_source_card(release, receipt)
    source = None
    if card is not None:
        source = {
            'release_id': release.release_id, 'language': card.language,
            'card_id': card.card_id, 'segment_id': card.segment_id,
            'start': card.start, 'end': card.end,
        }
    return {
        'kind': receipt.kind, 'request_id': receipt.request_id,
        'receipt_id': receipt.receipt_id, 'seq': receipt.seq, 'beat': receipt.beat,
        'text': receipt.frame['text'], 'source': source,
    }
