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


if __name__ == '__main__':
    main()
