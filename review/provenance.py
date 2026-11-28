from screen.state import is_split_frame
from show.session import Problem


def _resolve_column(release, receipt, language, column):
    source = column.get('source')
    if source is None:
        if column.get('text') is not None:
            raise Problem(409, 'review_source_mismatch', receipt_id=receipt.receipt_id)
        return {'text': None, 'source': None}
    if receipt.kind != 'display' or receipt.release_id != release.release_id:
        raise Problem(409, 'review_source_mismatch', receipt_id=receipt.receipt_id)
    card = release.table.card_at(language, receipt.beat)
    if card is None:
        raise Problem(409, 'review_source_mismatch', receipt_id=receipt.receipt_id)
    expected = {
        'release_id': release.release_id, 'language': language,
        'card_id': card.card_id, 'segment_id': card.segment_id,
    }
    if source != expected or column.get('text') != card.text:
        raise Problem(409, 'review_source_mismatch', receipt_id=receipt.receipt_id)
    return {
        'text': card.text,
        'source': {
            'release_id': release.release_id, 'language': language,
            'card_id': card.card_id, 'segment_id': card.segment_id,
            'start': card.start, 'end': card.end,
        },
    }


def build_review_entry(release, receipt):
    base = {
        'kind': receipt.kind, 'request_id': receipt.request_id,
        'receipt_id': receipt.receipt_id, 'seq': receipt.seq, 'beat': receipt.beat,
    }
    if is_split_frame(receipt.frame):
        columns = {}
        for language, column in receipt.frame.items():
            columns[language] = _resolve_column(release, receipt, language, column)
        base['columns'] = columns
        return base
    column = _resolve_column(release, receipt, receipt.language, receipt.frame)
    base['text'] = column['text']
    base['source'] = column['source']
    return base
