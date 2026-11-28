"""Screen-local per-language protection obligations.

A screen may carry an obligation for a language: while it does, any whole-screen
replacement that drops that language is refused. Operations carry a deterministic
``op_id`` so the show side can safely re-send them after a lost reply; a stored
mark makes redelivery a no-op.
"""

from screen.state import ProtectionNotDisplayed, displayed_languages


def protect_language(store, operation):
    show = operation['show']
    op_id = operation['op_id']
    language = operation['language']
    with store.transaction() as db:
        mark = store.read_mark(db, show, op_id)
        if mark is not None:
            return mark['result']
        installed = store.read_screen(db, show)
        origin = installed['origins'].get(language)
        if origin is None or language not in displayed_languages(installed['frame']):
            raise ProtectionNotDisplayed(language)
        obligations = dict(installed['obligations'])
        obligations[language] = {
            'epoch': operation['epoch'],
            'handoff': operation.get('handoff'),
            'origin': origin,
        }
        store.save_obligations(db, show, obligations)
        result = {
            'language': language,
            'epoch': operation['epoch'],
            'target_request_id': origin['request_id'],
            'target_receipt_id': origin['receipt_id'],
        }
        store.save_mark(db, show, op_id, 'protect', {'result': result})
    return result


def release_language(store, operation):
    show = operation['show']
    op_id = operation['op_id']
    language = operation['language']
    with store.transaction() as db:
        mark = store.read_mark(db, show, op_id)
        if mark is not None:
            return mark['result']
        installed = store.read_screen(db, show)
        obligations = dict(installed['obligations'])
        current = obligations.get(language)
        released = False
        if current is not None and current.get('epoch') == operation['epoch']:
            del obligations[language]
            store.save_obligations(db, show, obligations)
            released = True
        result = {'language': language, 'epoch': operation['epoch'], 'released': released}
        store.save_mark(db, show, op_id, 'release', {'result': result})
    return result
