from concurrent.futures import ThreadPoolExecutor

from examples.demo import expect
from tests.support import ExhibitionTest, signer_process


class CaptureTests(ExhibitionTest):
    def test_t5_stable_proof(self):
        day = self.start_day()
        p = self.show('A', 'P', 'initial-p')
        r = self.show('B', 'R', 'initial-r')
        signed = self.sign('stable')
        self.assertEqual(signed['state'], 'issued')
        artifact = signed['artifact']
        self.assertEqual(artifact['session'], 'summer')
        self.assertEqual(artifact['origins'], [
            {key: side[key] for key in ('screen', 'revision', 'picture', 'artwork', 'viewport', 'occurrence')}
            for side in (p, r)
        ])
        original = self.retrieve(artifact['number'])
        self.assertEqual(original['artifact'], artifact)
        self.assertEqual([item['data'] for item in original['originals']], [
            day['artworks']['p']['data'], day['artworks']['r']['data'],
        ])

    def test_t6_return_occurrence(self):
        self.start_day()
        first = self.show('A', 'P', 'p-first')
        self.show('B', 'R', 'r-first')
        with ThreadPoolExecutor(max_workers=1) as pool, self.gates.hold(
            ('after', 'A'), ('after', 'B'), ('after', 'A'),
        ) as (first_p, middle_q, last_p):
            future = pool.submit(self.sign, 'interleaved')
            first_p.wait()
            self.show('A', 'X', 'x-middle')
            self.show('B', 'Q', 'q-middle')
            first_p.release.set()
            middle_q.wait()
            final_r = self.show('B', 'R', 'r-return')
            final_p = self.show('A', 'P', 'p-return')
            last_p.release.set()
            middle_q.release.set()
            result = future.result(timeout=18)
        self.assertNotEqual(first['occurrence'], final_p['occurrence'])
        if result['artifact'] is not None:
            pair = tuple(side['picture'] for side in result['artifact']['origins'])
            self.assertNotEqual(pair, ('P', 'Q'), 'PQ_MISISSUE: P/Q never appeared together')
        self.assertEqual(result, {'capture': 'interleaved', 'state': 'pending', 'artifact': None})
        self.retrieve('signature:interleaved', status=404)
        retried = self.sign('interleaved')
        self.assertEqual(retried['state'], 'issued')
        self.assertEqual([(side['picture'], side['occurrence']) for side in retried['artifact']['origins']], [
            ('P', final_p['occurrence']), ('R', final_r['occurrence']),
        ])

    def test_t7_pending_conflict_and_recovery(self):
        self.start_day()
        p = self.show('A', 'P', 'p-before')
        self.show('B', 'R', 'r-before')
        expect(self.control, '/device/readability', body={'screen': 'B', 'readable': False})
        self.assertEqual(self.sign('retry'), {'capture': 'retry', 'state': 'pending', 'artifact': None})
        self.retrieve('signature:retry', status=404)
        self.sign('retry', 'B', 'A', status=409)
        self.sign('retry', 'A', 'unknown', status=409)
        next_left = self.show('A', 'X', 'x-during')
        next_right = self.show('B', 'Q', 'q-during')
        self.assertGreater(next_left['occurrence'], p['occurrence'])
        self.assertIsNone(self.observe('B'))
        expect(self.control, '/device/readability', body={'screen': 'B', 'readable': True})
        signed = self.sign('retry')['artifact']
        self.assertEqual([(item['picture'], item['occurrence']) for item in signed['origins']], [
            ('X', next_left['occurrence']), ('Q', next_right['occurrence']),
        ])

    def test_t7_signer_interruption(self):
        self.start_day()
        self.show('A', 'P', 'p-before-cut')
        self.show('B', 'R', 'r-before-cut')
        self.stop_signer()
        with signer_process(self.program, self.observer) as (process, endpoint):
            with ThreadPoolExecutor(max_workers=1) as pool, self.gates.hold(('after', 'A')) as (blocked,):
                future = pool.submit(self.sign, 'with-interruption', base=endpoint)
                blocked.wait()
                process.kill()
                self.assertNotEqual(process.wait(timeout=8), 0)
                with self.assertRaises(OSError):
                    future.result(timeout=8)
                left = self.show('A', 'X', 'x-without-signer')
                right = self.show('B', 'Q', 'q-without-signer')
                self.assertEqual(self.observe('A')['picture'], 'X')
                self.assertEqual(self.observe('B')['picture'], 'Q')
        self.restart_signer()
        status = expect(self.signer, '/capture/status', query={'capture': 'with-interruption'})
        self.assertEqual(status['state'], 'pending')
        self.retrieve('signature:with-interruption', status=404)
        signed = self.sign('with-interruption')['artifact']
        self.assertEqual([item['occurrence'] for item in signed['origins']], [left['occurrence'], right['occurrence']])
        self.assertEqual([item['picture'] for item in signed['origins']], ['X', 'Q'])
