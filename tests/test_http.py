from http.client import HTTPConnection
import json
from urllib.parse import urlsplit

from tests.fixture import CaptionCase


class HttpTests(CaptionCase):
    def test_malformed_json_does_not_write(self):
        base = urlsplit(self.base)
        connection = HTTPConnection(base.hostname, base.port, timeout=5)
        try:
            connection.request('POST', '/releases', body=b'{', headers={'Content-Type': 'application/json'})
            with connection.getresponse() as response:
                self.assertEqual(response.status, 400)
                self.assertEqual(json.load(response)['error'], 'malformed_json')
        finally:
            connection.close()
        self.assertEqual(self.release_count(), 0)
        self.assertEqual(self.call('/releases', [], status=422)['error'], 'expected_json_object')

    def test_unknown_resources(self):
        expected = {
            '/shows/unknown/progress': 'show_not_found',
            '/screens/left/receipts/missing': 'receipt_not_found',
            '/screens/unknown/receipts/missing': 'screen_not_found',
            '/screens/right/state?show=unknown': 'screen_state_not_found',
            '/reviews/missing': 'review_not_found',
        }
        for path, code in expected.items():
            with self.subTest(path=path):
                self.assertEqual(self.call(path, status=404)['error'], code)
        self.assertEqual(self.call('/screens/left/state', status=422)['error'], 'show_query_required')

    def test_receipt_from_other_show_is_rejected(self):
        release = self.ready_show()
        receipt = self.advance(1)['orders']['right']['receipt']
        self.load(release['release_id'], show='another-show')
        error = self.report('right', receipt['request_id'], show='another-show', status=409)
        self.assertEqual(error['error'], 'report_route_mismatch')
        progress = self.call('/shows/another-show/progress')
        self.assertEqual(progress['screens']['right']['display'], [])
        self.assertEqual(self.state('right', show='another-show')['seq'], 0)

    def test_progress_reads_do_not_deliver_held_order(self):
        self.ready_show()
        self.screens.hold_next('display', 'right')
        pending = self.advance(1)['orders']['right']['order']
        self.assertEqual(self.progress(), self.progress())
        self.assertEqual(self.state('right')['seq'], 0)
        self.original('right', pending['order_id'], status=404)
        receipt = self.screens.deliver_held('display', 'right').to_dict()
        self.assertEqual(receipt['seq'], 1)
        self.assertEqual(self.progress()['screens']['right']['pending'], [pending])
        self.assertEqual(self.report('right', pending['order_id']), receipt)
        self.assertEqual(self.progress()['screens']['right']['pending'], [])
