from tests.fixture import CaptionCase, day_sample


class ReviewTests(CaptionCase):
    def _lost_right_reply(self, *, beat=1):
        self.screens.drop_reply_next('display', 'right')
        result = self.advance(beat)['orders']
        self.assertEqual(result['right']['status'], 'pending')
        self.assertEqual(result['left']['status'], 'accepted')
        return result

    def test_missing_reply_blocks_close(self):
        self.ready_show()
        orders = self._lost_right_reply()
        order = orders['right']['order']
        self.assertEqual(self.progress()['screens']['right']['pending'], [order])
        pending = self.close_show(status=409)
        self.assertEqual(pending['pending'], [order['order_id']])
        self.assertIsNone(self.progress()['review_id'])
        original = self.original('right', order['order_id'])
        self.assertEqual(original['frame']['source']['segment_id'], 'E1')
        self.assertEqual(self.report('right', order['order_id']), original)
        closed = self.close_show()
        events = self.review(closed['review_id'])['screens']['right']['events']
        self.assertEqual([row['receipt_id'] for row in events], [original['receipt_id']])

    def test_receipt_after_restart(self):
        self.ready_show()
        order = self._lost_right_reply()['right']['order']
        order_id = order['order_id']
        original = self.original('right', order_id)
        self.assertEqual(original['seq'], 1)
        self.assertEqual(original['frame'], order['frame'])
        self.reopen()
        self.assertEqual(self.original('right', order_id), original)
        self.assertEqual(self.state('right')['frame'], original['frame'])
        self.assertEqual(self.state('right')['seq'], 1)
        self.advance(2)
        gap = self.state('right')
        resumed = self.advance(1)['orders']['right']
        self.assertEqual(resumed['order'], order)
        self.assertEqual(resumed['receipt'], original)
        self.assertEqual(self.state('right'), gap)
        self.assertEqual(self.progress()['screens']['right']['pending'], [])

    def test_per_screen_match(self):
        self.ready_show()
        order_results = self._lost_right_reply()
        left = order_results['left']['receipt']
        right_id = order_results['right']['order']['order_id']
        self.assertEqual(self.report('left', left['request_id']), left)
        self.assertEqual(self.report('left', left['request_id']), left)
        self.report('right', left['request_id'], status=404)
        self.assertEqual(self.close_show(status=409)['pending'], [right_id])
        progress = self.progress()['screens']
        self.assertEqual(progress['left']['display'], [left])
        self.assertEqual(progress['right']['display'], [])
        right = self.original('right', right_id)
        self.assertEqual(self.report('right', right_id), right)
        self.assertEqual(self.report('right', right_id), right)
        settled = self.progress()['screens']
        self.assertEqual(settled['left']['display'], [left])
        self.assertEqual(settled['right']['display'], [right])
        self.assertEqual(settled['right']['pending'], [])

    def test_retry_close(self):
        self.ready_show()
        order_id = self._lost_right_reply()['right']['order']['order_id']
        first = self.close_show(status=409)
        self.assertEqual(self.close_show(status=409), first)
        self.assertEqual(first['pending'], [order_id])
        with self.app.sessions.transaction(write=False) as db:
            self.assertIsNone(self.app.reviews.find_by_show(db, self.show))
        self.report('right', order_id)
        original = self.close_show()
        self.assertEqual(self.close_show('second-close'), original)
        self.assertEqual(self.advance(2, status=409)['error'], 'show_closed')
        with self.app.sessions.transaction(write=False) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM reviews').fetchone()[0], 1)

    def test_review_reopen(self):
        release = self.ready_show()
        right = self.advance(1)['orders']['right']['receipt']
        blank = self.blank()
        original = self.close_show()
        snapshot = self.review(original['review_id'])
        self.reopen()
        review = self.review(original['review_id'])
        self.assertEqual(review, snapshot)
        actual = review['screens']['right']
        self.assertEqual(actual['through_seq'], 2)
        rows = actual['events']
        self.assertEqual([(row['kind'], row['seq']) for row in rows], [('display', 1), ('blank', 2)])
        self.assertEqual([row['receipt_id'] for row in rows], [right['receipt_id'], blank['receipt_id']])
        self.assertEqual(rows[0]['source']['release_id'], release['release_id'])
        self.assertEqual(rows[0]['source']['segment_id'], 'E1')
        self.assertIsNone(rows[1]['source'])

    def test_actual_order(self):
        self.ready_show()
        self.advance(1)
        held_order = self._lost_right_reply(beat=2)['right']['order']
        blank = self.blank()
        receipt = self.original('right', held_order['order_id'])
        mid = self.progress()['screens']['right']
        self.assertEqual(mid['blank'], [blank])
        self.assertEqual(mid['pending'], [held_order])
        self.assertEqual(self.report('right', held_order['order_id']), receipt)
        review = self.review(self.close_show()['review_id'])
        events = review['screens']['right']['events']
        self.assertEqual([(row['kind'], row['seq'], row['text']) for row in events], [
            ('display', 1, 'Bienvenidos al centro comunitario.'),
            ('display', 2, None), ('blank', 3, None),
        ])
        self.assertIsNone(events[1]['source'])
        self.assertEqual(events[1]['receipt_id'], receipt['receipt_id'])
        self.assertEqual(events[2]['receipt_id'], blank['receipt_id'])

    def test_frozen_source(self):
        old = self.ready_show()
        self.advance(1)
        updated = day_sample()['segments']
        next(row for row in updated if row['segment_id'] == 'Z1')['text'] = '校订后的开场。'
        new = self.release(updated)
        self.assertNotEqual(new['release_id'], old['release_id'])
        self.assertTrue(self.load(new['release_id'], show='next-talk')['ready'])
        new_frame = self.advance(1, show='next-talk')['orders']['left']['receipt']['frame']
        self.assertEqual(new_frame['text'], '校订后的开场。')
        closed = self.close_show()
        self.reopen()
        events = self.review(closed['review_id'])['screens']['left']['events']
        self.assertEqual(events[0]['text'], '欢迎来到社区中心。')
        self.assertEqual(events[0]['source']['release_id'], old['release_id'])
        self.assertEqual(events[0]['source']['segment_id'], 'Z1')

    def test_fixed_close(self):
        self.ready_show()
        orders = self.advance(1)['orders']
        closed = self.close_show()
        snapshot = self.review(closed['review_id'])
        self.assertEqual(self.close_show(), closed)
        self.assertEqual(self.advance(1)['orders'], orders)
        before = self.state('right')['seq']
        self.assertEqual(self.review(closed['review_id']), snapshot)
        self.assertEqual(self.state('right')['seq'], before)
        late = self.blank(request_id='after-cut')
        self.assertEqual(late['seq'], before + 1)
        self.assertEqual(self.review(closed['review_id']), snapshot)
        self.assertEqual(self.close_show('after-cut-close'), closed)

    def test_reopen_same_store(self):
        release = self.ready_show()
        first = self.advance(1)['orders']
        self.blank()
        closed = self.close_show()
        expected = self.review(closed['review_id'])
        progress = self.progress()
        states = {screen: self.state(screen) for screen in ('left', 'right')}
        for _ in range(2):
            self.reopen()
            self.assertEqual(self.release_count(), 1)
            self.assertEqual(self.progress(), progress)
            self.assertEqual(self.review(closed['review_id']), expected)
            for screen, state in states.items():
                self.assertEqual(self.state(screen), state)
                receipt = first[screen]['receipt']
                self.assertEqual(self.original(screen, receipt['request_id']), receipt)
        self.assertTrue(self.load(release['release_id'], show='new-session')['ready'])
        self.assertEqual(self.advance(1, show='new-session')['orders']['right']['receipt']['seq'], 1)

    def test_close_recovers_unreported_blank(self):
        self.ready_show()
        self.advance(1)
        self.screens.hold_next('blank_report', 'right')
        blank = self.blank()
        self.assertEqual(self.progress()['screens']['right']['blank'], [])
        closed = self.close_show()
        self.screens.deliver_held('blank_report', 'right')
        self.assertEqual(self.progress()['screens']['right']['blank'], [blank])
        events = self.review(closed['review_id'])['screens']['right']['events']
        self.assertEqual(events[-1]['receipt_id'], blank['receipt_id'])
