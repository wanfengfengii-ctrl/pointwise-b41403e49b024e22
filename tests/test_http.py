from concurrent.futures import ThreadPoolExecutor

from examples.demo import expect
from tests.support import ExhibitionTest


class HttpTests(ExhibitionTest):
    def test_observation_interface_and_mixed_exhibitions(self):
        self.start_day()
        self.assertIsNone(self.observe('unknown', self.observer))
        self.show('A', 'P', 'p-summer')
        first_right = self.show('B', 'R', 'r-summer')
        self.assertEqual(self.observe('B', self.observer)['occurrence'], first_right['occurrence'])
        expect(self.observer, '/receipt', query={'screen': 'B', 'action': 'r-summer'}, status=404)
        expect(self.signer, '/observe', query={'screen': 'B'}, status=404)
        self.start_day('autumn')
        self.show('B', 'Q', 'q-autumn')
        self.assertEqual(self.sign('inter-show')['state'], 'pending')
        self.show('A', 'X', 'x-autumn')
        self.assertEqual(self.sign('inter-show')['artifact']['session'], 'autumn')

    def test_concurrent_requests_share_one_signature(self):
        self.start_day()
        self.show('A', 'P', 'p-concurrent')
        self.show('B', 'R', 'r-concurrent')
        with ThreadPoolExecutor(max_workers=2) as pool, self.gates.hold(('before', 'A')) as (first,):
            slower = pool.submit(self.sign, 'shared')
            first.wait()
            faster = pool.submit(self.sign, 'shared')
            fast_result = faster.result(timeout=8)
            first.release.set()
            slow_result = slower.result(timeout=8)
        self.assertEqual(fast_result['state'], 'issued')
        self.assertEqual(slow_result, fast_result)
        close = expect(self.control, '/close', body={'session': 'summer'})
        self.assertEqual(close['signatures'], [fast_result['artifact']['number']])

    def test_request_rejections(self):
        self.start_day(opened=False)
        missing = expect(self.signer, '/capture', body={'capture': 'new'}, status=400)
        self.assertEqual(missing['error'], 'missing_field')
        self.sign('same', 'A', 'A', status=422)
        expect(self.signer, '/capture/status', query={'capture': 'same'}, status=404)
        expect(self.control, '/device/reopen', body={'screen': 'unknown'}, status=404)
        expect(self.control, '/device/readability', body={'screen': 'A', 'readable': 1}, status=422)
