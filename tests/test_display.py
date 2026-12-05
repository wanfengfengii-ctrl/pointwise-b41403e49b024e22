from copy import deepcopy

from examples.demo import expect
from tests.support import ExhibitionTest


class DisplayTests(ExhibitionTest):
    def test_t3_dispatch_does_not_show(self):
        self.start_day()
        first = self.show('A', 'P', 'old-p')
        right = self.show('B', 'R', 'old-r')
        queued = self.dispatch('A', 'X', 'next-x')
        self.assertEqual(queued['state'], 'dispatched')
        self.assertEqual(queued['target']['picture'], 'X')
        self.assertEqual(expect(self.control, '/turn', query={'action': 'next-x'}), queued)
        for base in (self.control, self.observer):
            sample = self.observe('A', base)
            self.assertEqual((sample['picture'], sample['occurrence']), ('P', first['occurrence']))
        result = self.sign('dispatch-gap')['artifact']
        self.assertEqual([(side['picture'], side['occurrence']) for side in result['origins']], [
            ('P', first['occurrence']), ('R', right['occurrence']),
        ])

    def test_t3_turn_conflict_and_fixed_target(self):
        day = self.start_day()
        p, x = day['entries'][:2]
        args = {'session': 'summer', 'screen': 'A', 'item': p['item'], 'action': 'turn-1'}
        saved = expect(self.control, '/turn', body=args)
        self.assertEqual(saved['state'], 'queued')
        self.assertEqual(expect(self.control, '/turn', body=args), saved)
        expect(self.control, '/turn', body={**args, 'item': x['item']}, status=409)
        dispatched = expect(self.control, '/dispatch', body={'action': 'turn-1'})
        self.assertEqual(expect(self.control, '/turn', body=args), dispatched)
        queues = deepcopy(day['queues'])
        queues['A'].reverse()
        expect(self.control, '/plan', body={'session': 'summer', 'queues': queues})
        self.assertEqual(expect(self.control, '/turn', body=args), dispatched)
        actual = expect(self.control, '/present', body={'screen': 'A', 'action': 'turn-1'})
        self.assertEqual(actual['presentation']['picture'], 'P')

    def test_t4_reopen_and_same_action_replay(self):
        self.start_day()
        first = self.show('A', 'P', 'p-first')
        other = self.show('A', 'X', 'x-middle')
        expect(self.control, '/device/reopen', body={'screen': 'A'})
        self.assertIsNone(self.observe('A'))
        blank_replay = expect(self.control, '/present', body={'screen': 'A', 'action': 'p-first'})
        self.assertEqual(blank_replay['presentation'], first)
        self.assertIsNone(self.observe('A'))
        latest = self.show('A', 'P', 'p-latest')
        self.assertEqual(latest['occurrence'], other['occurrence'] + 1)
        self.assertGreater(latest['epoch'], first['epoch'])
        replay = expect(self.control, '/present', body={'screen': 'A', 'action': 'p-latest'})
        self.assertEqual(replay['presentation'], latest)
        self.assertEqual(self.observe('A')['occurrence'], latest['occurrence'])

    def test_t4_replay_old_leaves_current_unchanged(self):
        self.start_day()
        first = self.show('A', 'P', 'p-one')
        latest = self.show('A', 'X', 'x-two')
        receipt = expect(self.control, '/receipt', query={'screen': 'A', 'action': 'p-one'})
        replay = expect(self.control, '/present', body={'screen': 'A', 'action': 'p-one'})
        self.assertEqual(receipt, replay)
        self.assertEqual(replay['presentation'], first)
        self.assertEqual(self.observe('A')['occurrence'], latest['occurrence'])
        self.assertEqual(self.show('A', 'P', 'p-three')['occurrence'], latest['occurrence'] + 1)

    def test_t4_bad_confirmation(self):
        day = self.start_day()
        old = self.show('A', 'P', 'leading-p')
        target = day['entries'][1]
        expect(self.control, '/turn', body={
            'session': 'summer', 'screen': 'A', 'item': target['item'], 'action': 'waiting-x',
        })
        expect(self.control, '/present', body={'screen': 'A', 'action': 'absent'}, status=404)
        expect(self.control, '/present', body={'screen': 'A', 'action': 'waiting-x'}, status=409)
        expect(self.control, '/dispatch', body={'action': 'waiting-x'})
        expect(self.control, '/present', body={'screen': 'B', 'action': 'waiting-x'}, status=409)
        expect(self.control, '/receipt', query={'screen': 'A', 'action': 'waiting-x'}, status=404)
        self.assertEqual(self.observe('A')['occurrence'], old['occurrence'])
        self.assertIsNone(self.observe('B'))
        valid = expect(self.control, '/present', body={'screen': 'A', 'action': 'waiting-x'})
        self.assertEqual(valid['presentation']['occurrence'], old['occurrence'] + 1)
