import argparse
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
from threading import Thread
from urllib.error import HTTPError
from urllib.parse import parse_qs, unquote, urlsplit
from urllib.request import Request, urlopen

from intake.blank_match import initialize_blank_acceptance
from intake.display_match import initialize_display_acceptance
from intake.progress import read_progress
from intake.reports import receive_screen_report
from review.close import close_show
from review.lookup import ReviewStore, read_review
from screen.blank import blank_screen
from screen.display import apply_display
from screen.load import load_screen
from screen.protection import protect_language, release_language
from screen.receipts import get_receipt, read_receipt_snapshot
from screen.state import ScreenBlocked, ScreenConflict, ScreenStore
from script.catalog import ReleaseCatalog
from script.intake import InvalidRelease
from script.releases import freeze_release
from show.dispatch import advance_show
from show.handoff import read_handoff_status, request_handoff
from show.install import install_show
from show.outbox import DispatchLedger
from show.protection import enable_protection
from show.session import Problem, SCREEN_IDS, SessionStore


_IDENTIFIER = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}')
_MAX_BODY = 1_048_576


def _identifier(value, field):
    if not isinstance(value, str) or _IDENTIFIER.fullmatch(value) is None:
        raise Problem(422, 'invalid_identifier', field=field)
    return value


def _fields(body, *names):
    if set(body) != set(names):
        raise Problem(422, 'invalid_fields', required=list(names))


class LocalScreens:
    def __init__(self, stores):
        self.stores = stores

    def _store(self, screen):
        return self.stores[screen]

    def load(self, requested, cards):
        return load_screen(self._store(requested.screen), requested, cards)

    def display(self, command):
        return apply_display(self._store(command.screen), command)

    def original(self, screen, request_id):
        return get_receipt(self._store(screen), request_id)

    def snapshot(self, screen, show):
        return read_receipt_snapshot(self._store(screen), show)

    def inspect(self, screen, show):
        store = self._store(screen)
        with store.transaction(write=False) as db:
            state = store.read_screen(db, show, required=False)
            return None if state is None else store.inspection(state)

    def protect(self, operation):
        return protect_language(self._store(operation['screen']), operation)

    def release(self, operation):
        return release_language(self._store(operation['screen']), operation)

    def announce_blank(self, receipt, receive):
        receive(receipt)


class Application:
    def __init__(self, catalog, sessions, ledger, reviews, screens, transport):
        self.catalog = catalog
        self.sessions = sessions
        self.ledger = ledger
        self.reviews = reviews
        self.screens = screens
        self.transport = transport

    def _screen(self, screen):
        if not isinstance(screen, str) or screen not in self.screens:
            raise Problem(404, 'screen_not_found')
        return self.screens[screen]

    def _receive(self, receipt, *, show, screen, request_id, kind=None):
        return receive_screen_report(
            self.sessions, self.ledger, receipt, show=show, screen=screen,
            request_id=request_id, kind=kind,
        )

    def _blank(self, screen, show, request_id):
        store = self._screen(screen)
        with self.sessions.transaction(write=False) as db:
            self.sessions.read_show(db, show)
        try:
            receipt = blank_screen(store, show, request_id)
        except ScreenBlocked as error:
            raise Problem(409, 'screen_obligation_blocked', screen=screen,
                          blocking_languages=error.blocking_languages()) from error
        self.transport.announce_blank(receipt, lambda reply: self._receive(
            reply, show=show, screen=screen, request_id=request_id, kind='blank',
        ))
        return receipt.to_dict()

    def _screen_state(self, screen, query):
        fields = parse_qs(query, keep_blank_values=True)
        if set(fields) != {'show'} or len(fields['show']) != 1:
            raise Problem(422, 'show_query_required')
        show = _identifier(fields['show'][0], 'show')
        store = self._screen(screen)
        with store.transaction(write=False) as db:
            state = store.read_screen(db, show, required=False)
        if state is None:
            raise Problem(404, 'screen_state_not_found', screen=screen, show=show)
        return store.public_state(state)

    def _original(self, screen, request_id):
        self._screen(screen)
        receipt = self.transport.original(screen, request_id)
        if receipt is None:
            raise Problem(404, 'receipt_not_found', screen=screen, request_id=request_id)
        return receipt

    def route(self, method, target, body):
        try:
            url = urlsplit(target)
        except ValueError as error:
            raise Problem(400, 'invalid_path') from error
        parts = [unquote(part) for part in url.path.removeprefix('/').split('/')]
        match method, parts:
            case 'POST', ['releases']:
                return 201, freeze_release(self.catalog, body).to_dict()
            case 'POST', ['shows', show, 'load']:
                _fields(body, 'release_id', 'screens', 'request_id')
                return 200, install_show(
                    self.sessions, self.catalog, self.transport, _identifier(show, 'show'),
                    _identifier(body['release_id'], 'release_id'), body['screens'],
                    _identifier(body['request_id'], 'request_id'),
                )
            case 'POST', ['shows', show, 'advance']:
                if set(body) not in ({'beat', 'request_id'}, {'beat', 'request_id', 'languages'}):
                    raise Problem(422, 'invalid_fields',
                                  required=['beat', 'request_id', 'languages'])
                return 200, advance_show(
                    self.sessions, self.catalog, self.ledger, self.transport,
                    _identifier(show, 'show'), body['beat'],
                    _identifier(body['request_id'], 'request_id'),
                    body.get('languages'),
                )
            case 'POST', ['shows', show, 'protection']:
                _fields(body, 'owners')
                return 200, enable_protection(
                    self.sessions, self.ledger, self.transport,
                    _identifier(show, 'show'), body['owners'],
                )
            case 'POST', ['shows', show, 'handoffs']:
                _fields(body, 'request_id', 'language', 'from_screen', 'to_screen')
                return 200, request_handoff(
                    self.sessions, self.transport, _identifier(show, 'show'),
                    _identifier(body['request_id'], 'request_id'), body['language'],
                    body['from_screen'], body['to_screen'],
                )
            case 'GET', ['shows', show, 'handoffs', request_id]:
                return 200, read_handoff_status(
                    self.sessions, _identifier(show, 'show'),
                    _identifier(request_id, 'request_id'),
                )
            case 'POST', ['screens', screen, 'blank']:
                _fields(body, 'show', 'request_id')
                return 200, self._blank(screen, _identifier(body['show'], 'show'),
                                        _identifier(body['request_id'], 'request_id'))
            case 'GET', ['screens', screen, 'receipts', request_id]:
                receipt = self._original(screen, _identifier(request_id, 'request_id'))
                return 200, receipt.to_dict()
            case 'GET', ['screens', screen, 'state']:
                return 200, self._screen_state(screen, url.query)
            case 'POST', ['shows', show, 'reports']:
                _fields(body, 'screen', 'request_id')
                show = _identifier(show, 'show')
                request_id = _identifier(body['request_id'], 'request_id')
                screen = body['screen']
                with self.sessions.transaction(write=False) as db:
                    self.sessions.read_show(db, show)
                original = self._original(screen, request_id)
                receipt = self._receive(original, show=show, screen=screen, request_id=request_id)
                return 200, receipt.to_dict()
            case 'GET', ['shows', show, 'progress']:
                return 200, read_progress(self.sessions, self.ledger, _identifier(show, 'show'))
            case 'POST', ['shows', show, 'close']:
                _fields(body, 'request_id')
                return 200, close_show(
                    self.sessions, self.catalog, self.ledger, self.reviews, self.transport,
                    _identifier(show, 'show'), _identifier(body['request_id'], 'request_id'),
                )
            case 'GET', ['reviews', review_id]:
                return 200, read_review(self.sessions, self.reviews,
                                        _identifier(review_id, 'review_id'))
        raise Problem(404, 'route_not_found')


def build_application(data_dir, *, transport_factory=LocalScreens):
    root = Path(data_dir)
    root.mkdir(parents=True, exist_ok=True)
    stage_path = root / 'stage.sqlite3'
    catalog = ReleaseCatalog(stage_path)
    catalog.initialize()
    sessions = SessionStore(stage_path)
    sessions.initialize()
    ledger = DispatchLedger(sessions)
    ledger.initialize()
    with sessions.transaction() as db:
        initialize_display_acceptance(db)
        initialize_blank_acceptance(db)
    reviews = ReviewStore(sessions)
    reviews.initialize()
    screens = {screen: ScreenStore(root / f'{screen}.sqlite3', screen) for screen in SCREEN_IDS}
    for store in screens.values():
        store.initialize()
    return Application(catalog, sessions, ledger, reviews, screens, transport_factory(screens))


def make_handler(application):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self._handle('GET')

        def do_POST(self):
            self._handle('POST')

        def log_request(self, code='-', size='-'):
            if str(code).startswith('5'):
                super().log_request(code, size)

        def _read_json(self):
            try:
                size = int(self.headers.get('Content-Length', '0'))
            except ValueError as error:
                raise Problem(400, 'invalid_content_length') from error
            if size <= 0 or size > _MAX_BODY:
                raise Problem(400, 'invalid_content_length')
            try:
                body = json.loads(self.rfile.read(size))
            except (ValueError, RecursionError) as error:
                raise Problem(400, 'malformed_json') from error
            if not isinstance(body, dict):
                raise Problem(422, 'expected_json_object')
            return body

        def _handle(self, method):
            try:
                body = self._read_json() if method == 'POST' else {}
                status, payload = application.route(method, self.path, body)
            except Problem as error:
                status, payload = error.status, error.body
            except InvalidRelease as error:
                status, payload = 422, {'error': 'invalid_release', 'detail': str(error)}
            except ScreenBlocked as error:
                status, payload = 409, {'error': 'screen_obligation_blocked',
                                        'blocking_languages': error.blocking_languages()}
            except ScreenConflict as error:
                status, payload = 409, {'error': str(error)}
            data = json.dumps(payload, ensure_ascii=True).encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    return Handler


@contextmanager
def loopback_server(application):
    with ThreadingHTTPServer(('127.0.0.1', 0), make_handler(application)) as server:
        worker = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True)
        worker.start()
        try:
            yield f'http://127.0.0.1:{server.server_port}'
        finally:
            server.shutdown()
            worker.join()


def request_json(base, path, body=None):
    data = json.dumps(body).encode('utf-8') if body is not None else None
    request = Request(base + path, data=data, headers={'Content-Type': 'application/json'})
    try:
        response = urlopen(request, timeout=5)
    except HTTPError as error:
        response = error
    with response:
        return response.status, json.load(response)


def main(argv=None):
    parser = argparse.ArgumentParser(description='Serve the community caption desk')
    parser.add_argument('--data-dir', required=True)
    parser.add_argument('--port', default=8765, type=int)
    args = parser.parse_args(argv)
    application = build_application(args.data_dir)
    with ThreadingHTTPServer(('127.0.0.1', args.port), make_handler(application)) as server:
        print(f'Listening on http://127.0.0.1:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return


if __name__ == '__main__':
    main()
