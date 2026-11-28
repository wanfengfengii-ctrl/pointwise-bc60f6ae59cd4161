import json

from tests.fixture import CaptionCase, handoff_sample

BOTH = ['zh', 'es']
ZH = ['zh']
EMPTY = {'text': None, 'source': None}


class PilotSetupTests(CaptionCase):
    show = 'map-talk'

    def _ready_one(self, request_id='first'):
        _, sample = self.ready_pilot()
        self.advance(1, request_id, languages={'left': BOTH, 'right': BOTH})
        return sample

    def test_protection_requires_displayed_languages(self):
        _, sample = self.ready_pilot()
        blocked = self.enable_protection({'zh': 'left', 'es': 'right'}, status=409)
        self.assertEqual(blocked['error'], 'protection_language_not_displayed')
        self.assertEqual(blocked['languages'], ['zh', 'es'])
        self.advance(1, 'b1', languages={'left': BOTH, 'right': BOTH})
        self.assertEqual(self.enable_protection({'zh': 'left', 'es': 'right'}),
                         {'show': self.show, 'owners': {'zh': 'left', 'es': 'right'}})

    def test_protection_idempotent_and_conflicting(self):
        self._ready_one()
        first = self.enable_protection({'zh': 'right', 'es': 'left'})
        self.assertEqual(first, {'show': self.show, 'owners': {'zh': 'right', 'es': 'left'}})
        self.assertEqual(self.enable_protection({'zh': 'right', 'es': 'left'}), first)
        clash = self.enable_protection({'zh': 'left', 'es': 'right'}, status=409)
        self.assertEqual(clash['error'], 'protection_conflict')

    def test_protection_requires_pilot_and_no_pending(self):
        # ordinary single-language show: protection unavailable
        self.ready_show()
        unavailable = self.enable_protection({'zh': 'left', 'es': 'right'}, status=409)
        self.assertEqual(unavailable['error'], 'protection_not_available')

    def test_advance_requires_pilot_languages(self):
        self.ready_pilot()
        missing = self.advance(1, 'b1', status=422)
        self.assertEqual(missing['error'], 'languages_required')
        bad = self.advance(1, 'b1', languages={'left': ['zh', 'zh'], 'right': []}, status=422)
        self.assertEqual(bad['error'], 'invalid_languages')

    def test_language_change_conflicts_on_same_request(self):
        self._ready_one()
        self.advance(2, 'b2', languages={'left': BOTH, 'right': ZH})
        conflict = self.advance(2, 'b2', languages={'left': BOTH, 'right': BOTH}, status=409)
        self.assertEqual(conflict['error'], 'advance_request_conflict')


class PilotHandoffTests(CaptionCase):
    show = 'map-talk'

    def setUp(self):
        super().setUp()
        self.ready_pilot()
        self.advance(1, 'b1', languages={'left': BOTH, 'right': BOTH})
        self.enable_protection({'zh': 'right', 'es': 'left'})

    def test_pending_until_target_displays_then_done(self):
        self.advance(2, 'b2', languages={'left': BOTH, 'right': ZH})
        pending = self.handoff('es-to-right', 'es', 'left', 'right')
        self.assertEqual(pending['status'], 'pending')
        blocked = self.blank('left', 'bl', status=409)
        self.assertEqual(blocked['blocking_languages'], ['es'])
        # query does not advance
        self.assertEqual(self.handoff_status('es-to-right')['status'], 'pending')
        self.advance(3, 'b3', languages={'left': BOTH, 'right': BOTH})
        done = self.handoff('es-to-right', 'es', 'left', 'right')
        self.assertEqual(done['status'], 'done')
        receipt = done['receipt']
        self.assertEqual((receipt['show'], receipt['language'], receipt['from_screen'],
                          receipt['to_screen']), (self.show, 'es', 'left', 'right'))
        origin = self.original('right', receipt['target_request_id'])
        self.assertEqual(origin['beat'], 3)
        self.assertEqual(origin['frame']['es']['source']['segment_id'], 'E2')

    def test_old_display_receipt_remains_distinct(self):
        beat_one = self.advance(1, 'b1')['orders']['right']['receipt']
        # beat 2: right drops es, so the handoff must wait
        self.advance(2, 'b2', languages={'left': BOTH, 'right': ZH})
        self.assertEqual(self.handoff('es-to-right', 'es', 'left', 'right')['status'],
                         'pending')
        self.advance(3, 'b3', languages={'left': BOTH, 'right': BOTH})
        done = self.handoff('es-to-right', 'es', 'left', 'right')
        receipt = done['receipt']
        self.assertNotEqual(receipt['target_request_id'], beat_one['request_id'])
        origin = self.original('right', receipt['target_request_id'])
        self.assertEqual(origin['beat'], 3)
        self.assertEqual(origin['frame']['es']['source']['segment_id'], 'E2')
        self.assertEqual(self.original('right', beat_one['request_id']), beat_one)

    def test_dropped_protect_reply_protects_both_screens(self):
        self.screens.drop_reply_next('protect', 'right')
        pending = self.handoff('es-to-right', 'es', 'left', 'right')
        self.assertEqual(pending['status'], 'pending')
        self.assertEqual(self.blank('left', 'bl', status=409)['blocking_languages'], ['es'])
        self.assertIn('es', self.blank('right', 'br', status=409)['blocking_languages'])
        self.reopen()
        done = self.handoff('es-to-right', 'es', 'left', 'right')
        self.assertEqual(done['status'], 'done')
        origin = self.original('right', done['receipt']['target_request_id'])
        self.assertEqual(origin['frame']['es']['source']['segment_id'], 'E1')

    def test_different_parameters_conflict(self):
        self.advance(2, 'b2', languages={'left': BOTH, 'right': ZH})
        pending = self.handoff('es-to-right', 'es', 'left', 'right')
        self.assertEqual(pending['status'], 'pending')
        conflict = self.handoff('es-to-right', 'es', 'left', 'left', status=409)
        self.assertEqual(conflict['error'], 'handoff_request_conflict')

    def test_non_owner_source_rejected_terminal(self):
        rejected = self.handoff('es-to-left', 'es', 'right', 'left')
        self.assertEqual(rejected['status'], 'rejected')
        self.assertEqual(self.handoff_status('es-to-left')['status'], 'rejected')
        again = self.handoff('es-to-left', 'es', 'right', 'left')
        self.assertEqual(again['status'], 'rejected')

    def test_same_language_single_flight(self):
        self.advance(2, 'b2', languages={'left': BOTH, 'right': ZH})
        self.handoff('es-to-right', 'es', 'left', 'right')
        busy = self.handoff('es-other', 'es', 'left', 'right', status=409)
        self.assertEqual(busy['error'], 'handoff_in_progress')

    def test_handoff_requires_enable_and_unknown_status(self):
        self.handoff_status('missing', status=404)
        # a fresh show without protection
        self.ready_pilot(show='unprotected')
        off = self.handoff('x', 'es', 'left', 'right', show='unprotected', status=409)
        self.assertEqual(off['error'], 'protection_not_enabled')


class PilotBlockedDisplayTests(CaptionCase):
    show = 'map-talk'

    def test_blocked_display_keeps_frame_and_reports(self):
        self.ready_pilot()
        self.advance(1, 'b1', languages={'left': BOTH, 'right': BOTH})
        self.enable_protection({'zh': 'left', 'es': 'left'})
        before = self.state('left')['frame']
        result = self.advance(2, 'b2', languages={'left': ZH, 'right': BOTH})
        self.assertEqual(result['orders']['left']['status'], 'blocked')
        self.assertEqual(result['orders']['left']['blocking_languages'], ['es'])
        self.assertEqual(self.state('left')['frame'], before)
        self.assertEqual(result['orders']['right']['status'], 'accepted')

    def test_blank_blocked_by_each_language(self):
        self.ready_pilot()
        self.advance(1, 'b1', languages={'left': BOTH, 'right': BOTH})
        self.enable_protection({'zh': 'right', 'es': 'left'})
        left = self.blank('left', 'bl', status=409)
        self.assertEqual(left['blocking_languages'], ['es'])
        right = self.blank('right', 'br', status=409)
        self.assertEqual(right['blocking_languages'], ['zh'])

    def test_same_language_update_allowed(self):
        self.ready_pilot()
        self.advance(1, 'b1', languages={'left': BOTH, 'right': BOTH})
        self.enable_protection({'zh': 'right', 'es': 'left'})
        # right protects zh, may update zh subtitle while keeping zh
        self.advance(2, 'b2', languages={'left': BOTH, 'right': BOTH})
        self.advance(3, 'b3', languages={'left': BOTH, 'right': ZH})
        self.assertEqual(self.state('right')['frame']['zh']['source']['segment_id'], 'Z2')
        self.assertEqual(self.state('right')['frame']['es'], EMPTY)


class PilotScenarioTwoTests(CaptionCase):
    show = 'map-talk'

    def test_sequential_handoffs_blank_and_review(self):
        self.ready_pilot()
        self.advance(1, 'b1', languages={'left': BOTH, 'right': BOTH})
        self.enable_protection({'zh': 'left', 'es': 'left'})
        self.assertEqual(self.handoff('es-to-right', 'es', 'left', 'right')['status'], 'done')
        blocked = self.blank('left', 'bl', status=409)
        self.assertEqual(blocked['blocking_languages'], ['zh'])
        self.assertEqual(self.handoff('zh-to-right', 'zh', 'left', 'right')['status'], 'done')
        self.screens.hold_next('blank_report', 'left')
        blank = self.blank('left', 'bl')
        self.assertEqual(self.progress()['screens']['left']['blank'], [])
        self.assertEqual(self.blank('left', 'bl'), blank)
        closed = self.close_show()
        self.screens.deliver_held('blank_report', 'left')
        review = self.review(closed['review_id'])
        self.assertEqual([(e['kind'], e['seq']) for e in review['screens']['left']['events']],
                         [('display', 1), ('blank', 2)])
        self.assertEqual(len(review['handoffs']), 2)
        self.assertEqual([h['language'] for h in review['handoffs']], ['es', 'zh'])
        self.reopen()
        self.assertEqual(self.review(closed['review_id']), review)
        self.assertEqual(self.blank('left', 'bl'), blank)


class PilotScenarioThreeTests(CaptionCase):
    show = 'map-talk'

    def test_back_and_forth_and_stale_release(self):
        self.ready_pilot()
        self.advance(1, 'b1', languages={'left': BOTH, 'right': BOTH})
        self.enable_protection({'zh': 'left', 'es': 'left'})
        first = self.handoff('es-to-right', 'es', 'left', 'right')
        self.assertEqual(first['status'], 'done')
        self.assertEqual(self.handoff('es-to-left', 'es', 'right', 'left')['status'], 'done')
        self.blank('right', 'br')
        # replay the old release that allowed the left screen to drop es
        from screen.protection import release_language
        store = self.screens.stores['left']
        stale = {'screen': 'left', 'show': self.show, 'op_id': 'es-to-right:release',
                 'language': 'es', 'epoch': 1}
        release_language(store, stale)
        # left must still protect es after the stale release attempt
        before = self.state('left')['frame']
        result = self.advance(2, 'b2', languages={'left': ZH, 'right': BOTH})
        self.assertEqual(result['orders']['left']['status'], 'blocked')
        self.assertEqual(result['orders']['left']['blocking_languages'], ['es'])
        self.assertEqual(self.state('left')['frame'], before)

    def test_close_waits_for_pending_handoff(self):
        self.ready_pilot()
        self.advance(1, 'b1', languages={'left': BOTH, 'right': BOTH})
        self.enable_protection({'zh': 'right', 'es': 'left'})
        self.advance(2, 'b2', languages={'left': BOTH, 'right': ZH})
        self.handoff('es-to-right', 'es', 'left', 'right')
        pending = self.close_show(status=409)
        self.assertEqual(pending['pending_handoffs'], ['es-to-right'])

    def test_dropped_release_reply_left_can_still_be_blocked_by_other_language(self):
        self.ready_pilot()
        self.advance(1, 'b1', languages={'left': BOTH, 'right': BOTH})
        self.enable_protection({'zh': 'left', 'es': 'left'})
        self.screens.drop_reply_next('release', 'left')
        self.assertEqual(self.handoff('es-to-right', 'es', 'left', 'right')['status'],
                         'pending')
        # es obligation already gone from left locally, zh remains
        self.assertEqual(self.blank('left', 'bl', status=409)['blocking_languages'], ['zh'])
        self.assertEqual(self.handoff('es-to-right', 'es', 'left', 'right')['status'], 'done')

    def test_screen_without_obligation_may_blank(self):
        self.ready_pilot()
        self.advance(1, 'b1', languages={'left': BOTH, 'right': BOTH})
        self.enable_protection({'zh': 'right', 'es': 'right'})
        # left owns nothing, can clear even while reports are unavailable
        self.screens.hold_next('blank_report', 'left')
        blank = self.blank('left', 'bl')
        self.assertEqual(blank['frame'], {lang: EMPTY for lang in ('zh', 'es')})

    def test_delayed_takeover_reply_is_judged_by_current_display(self):
        self.ready_pilot()
        self.advance(1, 'b1', languages={'left': BOTH, 'right': BOTH})
        self.enable_protection({'zh': 'right', 'es': 'left'})
        # hold the target takeover while right still shows es at beat 1
        self.screens.hold_next('protect', 'right')
        self.assertEqual(self.handoff('es-to-right', 'es', 'left', 'right')['status'],
                         'pending')
        self.advance(2, 'b2', languages={'left': BOTH, 'right': ZH})
        from screen.state import ProtectionNotDisplayed
        with self.assertRaises(ProtectionNotDisplayed):
            self.screens.deliver_held('protect', 'right')
        self.assertEqual(self.handoff_status('es-to-right')['status'], 'pending')
        self.advance(3, 'b3', languages={'left': BOTH, 'right': BOTH})
        done = self.handoff('es-to-right', 'es', 'left', 'right')
        self.assertEqual(done['status'], 'done')
        origin = self.original('right', done['receipt']['target_request_id'])
        self.assertEqual((origin['beat'], origin['frame']['es']['source']['segment_id']),
                         (3, 'E2'))
