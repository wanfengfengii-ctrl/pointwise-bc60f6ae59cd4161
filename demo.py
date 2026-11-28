import json
from pathlib import Path
from tempfile import TemporaryDirectory

from show.http import LocalScreens, build_application, loopback_server, request_json


class DayScreens(LocalScreens):
    def display(self, command):
        receipt = super().display(command)
        if command.screen == 'right' and command.beat == 3:
            return None
        return receipt


def expect(base, path, body=None, status=200):
    actual, result = request_json(base, path, body)
    assert actual == status, (path, actual, result)
    return result


def main():
    sample_path = Path(__file__).with_name('samples') / 'day.json'
    sample = json.loads(sample_path.read_text(encoding='utf-8'))
    show = sample['show']
    path = f'/shows/{show}'
    blank_request = {'show': show, 'request_id': 'cover-right'}
    with TemporaryDirectory(prefix='caption-day-') as directory:
        application = build_application(directory, transport_factory=DayScreens)
        with loopback_server(application) as base:
            release = expect(base, '/releases', {'segments': sample['segments']}, status=201)
            print('发行', release['release_id'])
            loaded = expect(base, f'{path}/load', {
                'release_id': release['release_id'], 'request_id': 'load-day',
                'screens': sample['screens'],
            })
            assert loaded['ready']
            actual_cards = []
            actual_texts = []
            for beat in (1, 2, 3):
                result = expect(base, f'{path}/advance', {'beat': beat, 'request_id': f'beat-{beat}'})
                orders = result['orders']
                actual_cards.append([
                    order['frame']['source']['segment_id'] if order['frame']['source'] else None
                    for order in (orders['left']['order'], orders['right']['order'])
                ])
                states = [expect(base, f'/screens/{screen}/state?show={show}')
                          for screen in ('left', 'right')]
                actual_texts.append([state['frame']['text'] for state in states])
                print(f'第 {beat} 拍实显', actual_texts[-1])
            expected_cards = [['Z1', 'E1'], ['Z1', None], ['Z2', 'E2']]
            expected_texts = [
                ['欢迎来到社区中心。', 'Bienvenidos al centro comunitario.'],
                ['欢迎来到社区中心。', None],
                ['请看下一张地图。', 'Miren el siguiente mapa.'],
            ]
            assert actual_cards == expected_cards
            assert actual_texts == expected_texts
            assert orders['right']['status'] == 'pending'
            order_id = orders['right']['order']['order_id']
            recovered = expect(base, f'/screens/right/receipts/{order_id}')
            assert recovered['frame']['source']['segment_id'] == 'E2'
            blank = expect(base, '/screens/right/blank', blank_request)
            assert blank['seq'] == recovered['seq'] + 1
            close_request = {'request_id': 'close-day'}
            pending = expect(base, f'{path}/close', close_request, status=409)
            assert pending['pending'] == [order_id]
            print('散场待核', pending['pending'])
            reported = expect(base, f'{path}/reports', {'screen': 'right', 'request_id': order_id})
            assert reported == recovered
            closed = expect(base, f'{path}/close', close_request)
            review_path = f'/reviews/{closed["review_id"]}'
            review = expect(base, review_path)
            expected_events = [
                ['display', 1, 'E1'], ['display', 2, None],
                ['display', 3, 'E2'], ['blank', 4, None],
            ]
            actual_events = [[row['kind'], row['seq'], row['source']['segment_id'] if row['source'] else None]
                             for row in review['screens']['right']['events']]
            assert actual_events == expected_events
            assert review['screens']['right']['events'][2]['receipt_id'] == recovered['receipt_id']
            assert review['screens']['right']['events'][3]['receipt_id'] == blank['receipt_id']
        with loopback_server(build_application(directory)) as base:
            assert expect(base, review_path) == review
            assert expect(base, '/screens/right/blank', blank_request) == blank
            assert expect(base, f'/screens/right/receipts/{order_id}') == recovered
        print('重开复盘', closed['review_id'], actual_events)
        evidence = {
            'case_id': 'V1.boundary_lookup',
            'input': {'segments': sample['segments'], 'beats': [1, 2, 3],
                      'screens': sample['screens']},
            'expected': expected_cards, 'actual': actual_cards,
            'downstream_expected': expected_texts, 'downstream_actual': actual_texts,
            'code_paths': ['script/segments.py', 'script/alignment.py', 'show/timeline.py',
                           'show/outbox.py', 'screen/display.py'],
            'oracle': '逐个手查 start <= beat < end，按样例原词核对两屏实际画面。',
        }
        print('POINTWISE_SCENARIO ' + json.dumps(evidence, ensure_ascii=False))
    pilot_demo()


def pilot_demo():
    sample_path = Path(__file__).with_name('samples') / 'handoff.json'
    sample = json.loads(sample_path.read_text(encoding='utf-8'))
    show = sample['show']
    path = f'/shows/{show}'
    both = {'left': ['zh', 'es'], 'right': ['zh', 'es']}
    right_no_es = {'left': ['zh', 'es'], 'right': ['zh']}
    with TemporaryDirectory(prefix='caption-pilot-') as directory:
        application = build_application(directory)
        with loopback_server(application) as base:
            release = expect(base, '/releases', {'segments': sample['segments']}, status=201)
            expect(base, f'{path}/load', {
                'release_id': release['release_id'], 'request_id': 'pilot-load',
                'screens': {'left': 'both', 'right': 'both'},
            })
            first = expect(base, f'{path}/advance', {'beat': 1, 'request_id': 'p1', 'languages': both})
            old_es = first['orders']['right']['receipt']
            owners = expect(base, f'{path}/protection', sample['protection']['split'])
            print('保显分工', owners['owners'])
            expect(base, f'{path}/advance', {'beat': 2, 'request_id': 'p2',
                                             'languages': right_no_es})
            pending = expect(base, f'{path}/handoffs', sample['handoffs']['es_to_right'])
            print('接替待核', pending['status'])
            blocked = expect(base, '/screens/left/blank', sample['blank_left'], status=409)
            print('左屏撤下被西语阻挡（旧回告不能放行）', blocked['blocking_languages'])
            assert expect(base, f'/screens/right/receipts/{old_es["request_id"]}') == old_es
            expect(base, f'{path}/advance', {'beat': 3, 'request_id': 'p3', 'languages': both})
            done = expect(base, f'{path}/handoffs', sample['handoffs']['es_to_right'])
            receipt = done['receipt']
            print('接替办成', receipt['receipt_id'])
            origin = expect(base, f'/screens/right/receipts/{receipt["target_request_id"]}')
            assert origin['beat'] == 3 and origin['frame']['es']['source']['segment_id'] == 'E2'
            assert receipt['target_request_id'] != old_es['request_id']
            expect(base, f'{path}/advance', {'beat': 4, 'request_id': 'p4', 'languages': both})
            still = expect(base, f'{path}/handoffs/es-to-right')
            assert still['receipt']['target_request_id'] == receipt['target_request_id']
            cleared = expect(base, '/screens/left/blank', sample['blank_left'])
            print('源屏解除后可撤', cleared['seq'])
            closed = expect(base, f'{path}/close', {'request_id': 'pilot-close'})
            review = expect(base, f'/reviews/{closed["review_id"]}')
            print('复盘接替', [h['language'] for h in review['handoffs']])
        with loopback_server(build_application(directory)) as base:
            assert expect(base, f'/reviews/{closed["review_id"]}') == review
            assert expect(base, '/screens/left/blank', sample['blank_left']) == cleared
            assert expect(base, f'{path}/handoffs/es-to-right') == still
        print('重开接替与复盘', closed['review_id'])


if __name__ == '__main__':
    main()
