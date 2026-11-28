from tests.fixture import CaptionCase


class PlaybackTests(CaptionCase):
    def test_unloaded_screen(self):
        self.screens.hold_next('load', 'right')
        release_id = self.release()['release_id']
        result = self.load(release_id)
        self.assertFalse(result['ready'])
        self.assertTrue(result['screens']['left']['confirmed'])
        self.assertFalse(result['screens']['right']['confirmed'])
        blocked = self.advance(1, status=409)
        self.assertEqual(blocked['missing'], ['right'])
        progress = self.progress()
        self.assertEqual(progress['beat'], 0)
        for screen in ('left', 'right'):
            self.assertEqual(progress['screens'][screen]['pending'], [])
            snapshot = self.screens.snapshot(screen, self.show)
            if screen == 'left':
                self.assertEqual(snapshot.receipts, ())
                self.assertEqual(snapshot.through_seq, 0)
            else:
                self.assertIsNone(snapshot)

    def test_resume_after_right_load(self):
        self.screens.drop_reply_next('load', 'right')
        release_id = self.release()['release_id']
        self.assertFalse(self.load(release_id)['ready'])
        self.assertEqual(self.state('right')['seq'], 0)
        self.advance(1, status=409)
        self.reopen()
        self.assertTrue(self.load(release_id)['ready'])
        results = self.advance(1)['orders']
        for screen in ('left', 'right'):
            receipt = results[screen]['receipt']
            self.assertEqual((receipt['kind'], receipt['seq'], receipt['beat']), ('display', 1, 1))
            self.assertEqual(self.original(screen, results[screen]['order']['order_id']), receipt)

    def test_fixed_orders_after_recovery(self):
        self.screens.hold_next('load', 'right')
        release_id = self.release()['release_id']
        self.assertFalse(self.load(release_id)['ready'])
        self.screens.deliver_held('load', 'right')
        self.assertTrue(self.load(release_id)['ready'])
        self.assertEqual(self.advance(2, status=409)['expected_beat'], 1)
        self.assertEqual(self.state('left')['seq'], 0)
        self.assertEqual(self.state('right')['seq'], 0)
        self.screens.hold_next('display', 'right')
        original = self.advance(1)['orders']
        self.assertEqual(original['right']['status'], 'pending')
        settled = self.advance(1)['orders']
        self.assertEqual(self.advance(2, 'beat-1', status=409)['error'], 'advance_request_conflict')
        self.assertEqual(self.advance(1)['orders'], settled)
        for screen in ('left', 'right'):
            self.assertEqual(original[screen]['order'], settled[screen]['order'])
            self.assertEqual(settled[screen]['receipt']['seq'], 1)
        self.assertEqual(self.screens.deliver_held('display', 'right').to_dict(), settled['right']['receipt'])
        self.assertEqual(self.state('right')['seq'], 1)

    def test_language_gap(self):
        self.ready_show()
        self.advance(1)
        second = self.advance(2)['orders']
        self.assertEqual(second['left']['receipt']['frame']['text'], '欢迎来到社区中心。')
        self.assertEqual(second['right']['receipt']['frame'], {'text': None, 'source': None})
        self.assertEqual(second['right']['receipt']['kind'], 'display')
        self.assertEqual(self.progress()['screens']['right']['blank'], [])

    def test_empty_replaces_previous(self):
        self.ready_show()
        first = self.advance(1)['orders']['right']['receipt']
        self.assertEqual(first['frame']['source']['segment_id'], 'E1')
        self.assertEqual(self.state('right')['frame'], first['frame'])
        second = self.advance(2)['orders']['right']['receipt']
        self.assertEqual(second['seq'], first['seq'] + 1)
        self.assertEqual(self.state('right')['frame'], {'text': None, 'source': None})
        self.assertEqual(self.original('right', first['request_id']), first)
        self.assertEqual(self.progress()['screens']['right']['display'], [first, second])

    def test_manual_blank(self):
        self.ready_show()
        self.advance(1)
        before = self.state('left')
        blank = self.blank()
        self.assertEqual((blank['screen'], blank['kind'], blank['seq'], blank['beat']),
                         ('right', 'blank', 2, None))
        self.assertEqual(self.state('right')['frame'], {'text': None, 'source': None})
        self.assertEqual(self.state('left'), before)
        progress = self.progress()['screens']
        self.assertEqual(progress['left']['blank'], [])
        self.assertEqual(progress['right']['blank'], [blank])

    def test_receipt_replay(self):
        self.ready_show()
        self.advance(1)
        blank = self.blank()
        self.advance(2)
        self.advance(3)
        state = self.state('right')
        self.assertEqual(state['frame']['source']['segment_id'], 'E2')
        self.reopen()
        self.assertEqual(self.blank(), blank)
        self.assertEqual(self.original('right', blank['request_id']), blank)
        self.assertEqual(self.report('right', blank['request_id']), blank)
        self.assertEqual(self.state('right'), state)
        self.assertEqual(self.progress()['screens']['right']['blank'], [blank])

    def test_blank_request_conflict(self):
        release = self.ready_show()
        self.advance(1)
        original = self.blank()
        self.assertTrue(self.load(release['release_id'], show='other-talk')['ready'])
        before = self.state('right')
        other_before = self.state('right', show='other-talk')
        progress = self.progress()
        conflict = self.blank(show='other-talk', status=409)
        self.assertEqual(conflict['error'], 'screen_request_conflict')
        self.assertEqual(self.state('right'), before)
        self.assertEqual(self.state('right', show='other-talk'), other_before)
        self.assertEqual(self.progress(), progress)
        self.assertEqual(self.original('right', original['request_id']), original)
        self.assertEqual(self.blank(), original)
