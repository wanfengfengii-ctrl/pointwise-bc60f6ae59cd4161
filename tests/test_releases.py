from copy import deepcopy

from tests.fixture import CaptionCase, day_sample


class ReleaseTests(CaptionCase):
    def test_adjacent_cards(self):
        release = self.ready_show()
        chinese = release['cards']['zh']
        self.assertEqual([(row['segment_id'], row['start'], row['end']) for row in chinese],
                         [('Z1', 1, 3), ('Z2', 3, 5)])
        self.assertEqual(self.state('left')['cards'], chinese)
        self.assertEqual(self.state('right')['cards'], release['cards']['es'])
        self.advance(1)
        second = self.advance(2)['orders']['left']['receipt']
        third = self.advance(3)['orders']['left']['receipt']
        self.assertEqual((second['frame']['source']['segment_id'], third['frame']['source']['segment_id']),
                         ('Z1', 'Z2'))
        self.assertEqual(self.state('left')['frame']['text'], '请看下一张地图。')

    def test_boundary_lookup(self):
        self.ready_show()
        actual = []
        for beat in range(1, 6):
            orders = self.advance(beat)['orders']
            sources = [orders[screen]['receipt']['frame']['source'] for screen in ('left', 'right')]
            actual.append(tuple(source['segment_id'] if source else None for source in sources))
        self.assertEqual(actual, [('Z1', 'E1'), ('Z1', None), ('Z2', 'E2'),
                                  ('Z2', 'E2'), (None, None)])
        self.assertEqual(self.state('left')['frame'], {'text': None, 'source': None})

    def test_load_identity(self):
        release = self.release()
        release_id = release['release_id']
        self.assertEqual(self.load('rel-missing', status=404)['error'], 'release_not_found')
        loaded = self.load(release_id)
        self.assertEqual(loaded['screens'], {
            'left': {'language': 'zh', 'confirmed': True},
            'right': {'language': 'es', 'confirmed': True},
        })
        for screen, language in day_sample()['screens'].items():
            state = self.state(screen)
            self.assertEqual((state['show'], state['screen'], state['release_id'], state['language']),
                             (self.show, screen, release_id, language))
            self.assertEqual(state['cards'], release['cards'][language])
            self.assertEqual(state['seq'], 0)
        self.advance(1)
        left = self.state('left')
        self.assertEqual(self.load(release_id), loaded)
        swapped = {'left': 'es', 'right': 'zh'}
        self.assertEqual(self.load(release_id, screens=swapped, status=409)['error'], 'show_load_conflict')
        self.assertEqual(self.state('left'), left)
        replacement = self.release()['release_id']
        self.load(replacement, status=409)
        self.assertEqual(self.state('left'), left)

    def test_overlapping_cards(self):
        original = self.release()
        rows = day_sample()['segments']
        next(row for row in rows if row['segment_id'] == 'Z1')['end'] = 4
        error = self.release(rows, status=422)
        self.assertIn('overlap in zh', error['detail'])
        self.assertNotIn('release_id', error)
        self.assertEqual(self.release_count(), 1)
        self.assertTrue(self.load(original['release_id'])['ready'])
        self.assertEqual(self.state('left')['cards'][0]['end'], 3)

    def test_invalid_input(self):
        for field, value in [('text', ''), ('text', ' \t\n'), ('start', 3.0),
                             ('start', True), ('end', 3), ('end', 2)]:
            with self.subTest(field=field, value=value):
                rows = deepcopy(day_sample()['segments'])
                rows[0][field] = value
                result = self.release(rows, status=422)
                self.assertEqual(result['error'], 'invalid_release')
                self.assertEqual(self.release_count(), 0)
        rows = day_sample()['segments']
        rows[0]['text'] = '  请看下一张地图。\n'
        self.assertEqual(self.release(rows)['cards']['zh'][1]['text'], rows[0]['text'])
