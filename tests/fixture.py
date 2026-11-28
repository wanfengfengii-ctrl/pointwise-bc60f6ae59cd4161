from collections import deque
from contextlib import ExitStack
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from show.http import LocalScreens, build_application, loopback_server, request_json


def day_sample():
    path = Path(__file__).resolve().parents[1] / 'samples' / 'day.json'
    return json.loads(path.read_text(encoding='utf-8'))


def handoff_sample():
    path = Path(__file__).resolve().parents[1] / 'samples' / 'handoff.json'
    return json.loads(path.read_text(encoding='utf-8'))


class GatedScreens(LocalScreens):
    def __init__(self, stores):
        super().__init__(stores)
        self.plans = {}
        self.held = {}

    def hold_next(self, operation, screen):
        self.plans.setdefault((operation, screen), deque()).append('hold')

    def drop_reply_next(self, operation, screen):
        self.plans.setdefault((operation, screen), deque()).append('drop_reply')

    def deliver_held(self, operation, screen):
        return self.held[(operation, screen)].popleft()()

    def replay(self, operation, screen, action):
        return self._deliver(operation, screen, action)

    def _deliver(self, operation, screen, action):
        key = (operation, screen)
        plan = self.plans.get(key)
        behavior = plan.popleft() if plan else None
        if behavior == 'hold':
            self.held.setdefault(key, deque()).append(action)
            return None
        result = action()
        return None if behavior == 'drop_reply' else result

    def load(self, requested, cards):
        deliver = super().load
        return self._deliver('load', requested.screen, lambda: deliver(requested, cards))

    def display(self, command):
        deliver = super().display
        return self._deliver('display', command.screen, lambda: deliver(command))

    def protect(self, operation):
        deliver = super().protect
        return self._deliver('protect', operation['screen'], lambda: deliver(operation))

    def release(self, operation):
        deliver = super().release
        return self._deliver('release', operation['screen'], lambda: deliver(operation))

    def announce_blank(self, receipt, receive):
        deliver = super().announce_blank
        return self._deliver('blank_report', receipt.screen, lambda: deliver(receipt, receive))


class CaptionCase(unittest.TestCase):
    show = 'community-talk'

    def setUp(self):
        storage = self.enterContext(TemporaryDirectory(prefix='caption-test-'))
        self.storage = Path(storage)
        self.server = ExitStack()
        self.addCleanup(self.server.close)
        self.reopen()

    def reopen(self):
        self.server.close()
        self.app = build_application(self.storage, transport_factory=GatedScreens)
        self.screens = self.app.transport
        self.base = self.server.enter_context(loopback_server(self.app))

    def call(self, path, body=None, status=200):
        received, payload = request_json(self.base, path, body)
        self.assertEqual(received, status, (path, payload))
        return payload

    def release(self, segments=None, status=201):
        if segments is None:
            segments = day_sample()['segments']
        return self.call('/releases', {'segments': segments}, status=status)

    def release_count(self):
        with self.app.sessions.transaction(write=False) as db:
            return db.execute('SELECT count(*) FROM releases').fetchone()[0]

    def load(self, release_id, *, show=None, screens=None, request_id='load', status=200):
        show = self.show if show is None else show
        screens = day_sample()['screens'] if screens is None else screens
        return self.call(f'/shows/{show}/load', {
            'release_id': release_id, 'screens': screens, 'request_id': request_id,
        }, status=status)

    def ready_show(self):
        release = self.release()
        self.assertTrue(self.load(release['release_id'])['ready'])
        return release

    def advance(self, beat, request_id=None, *, show=None, languages=None, status=200):
        show = self.show if show is None else show
        request_id = f'beat-{beat}' if request_id is None else request_id
        body = {'beat': beat, 'request_id': request_id}
        if languages is not None:
            body['languages'] = languages
        return self.call(f'/shows/{show}/advance', body, status=status)

    def blank(self, screen='right', request_id='stop-right', *, show=None, status=200):
        show = self.show if show is None else show
        return self.call(f'/screens/{screen}/blank', {'show': show, 'request_id': request_id}, status=status)

    def state(self, screen, *, show=None, status=200):
        show = self.show if show is None else show
        return self.call(f'/screens/{screen}/state?show={show}', status=status)

    def original(self, screen, request_id, *, status=200):
        return self.call(f'/screens/{screen}/receipts/{request_id}', status=status)

    def progress(self):
        return self.call(f'/shows/{self.show}/progress')

    def report(self, screen, request_id, *, show=None, status=200):
        show = self.show if show is None else show
        return self.call(f'/shows/{show}/reports', {'screen': screen, 'request_id': request_id}, status=status)

    def close_show(self, request_id='close', *, status=200):
        return self.call(f'/shows/{self.show}/close', {'request_id': request_id}, status=status)

    def review(self, review_id):
        return self.call(f'/reviews/{review_id}')

    # ---- pilot helpers ----

    def ready_pilot(self, *, show=None):
        sample = handoff_sample()
        show = self.show if show is None else show
        release = self.call('/releases', {'segments': sample['segments']}, status=201)
        loaded = self.load(release['release_id'], show=show,
                           screens={'left': 'both', 'right': 'both'})
        self.assertTrue(loaded['ready'])
        return release, sample

    def enable_protection(self, owners, *, show=None, status=200):
        show = self.show if show is None else show
        return self.call(f'/shows/{show}/protection', {'owners': owners}, status=status)

    def handoff(self, request_id, language, from_screen, to_screen, *, show=None, status=200):
        show = self.show if show is None else show
        return self.call(f'/shows/{show}/handoffs', {
            'request_id': request_id, 'language': language,
            'from_screen': from_screen, 'to_screen': to_screen,
        }, status=status)

    def handoff_status(self, request_id, *, show=None, status=200):
        show = self.show if show is None else show
        return self.call(f'/shows/{show}/handoffs/{request_id}', status=status)
