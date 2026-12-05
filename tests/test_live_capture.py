from concurrent.futures import ThreadPoolExecutor

from examples.demo import expect, running
from tests.support import ExhibitionTest

FIELDS = {"capture": "live", "session": "summer", "left_action": "P1", "right_action": "R1"}


class LiveCaptureTests(ExhibitionTest):
    def live(self, number, left_action, right_action, *, session="summer", status=200, base=None):
        return expect(base or self.signer, '/live-capture', body={
            'capture': number, 'session': session,
            'left_action': left_action, 'right_action': right_action,
        }, status=status)

    def test_live_capture_issues_with_action_origins(self):
        self.start_day()
        p = self.show('A', 'P', 'P1')
        r = self.show('B', 'R', 'R1')
        signed = self.live('C', 'P1', 'R1')
        self.assertEqual(signed['state'], 'issued')
        artifact = signed['artifact']
        self.assertEqual(artifact['number'], 'signature:C')
        self.assertEqual(artifact['session'], 'summer')
        self.assertEqual([side['action'] for side in artifact['origins']], ['P1', 'R1'])
        self.assertEqual([side['occurrence'] for side in artifact['origins']], [
            p['occurrence'], r['occurrence'],
        ])
        for side in artifact['origins']:
            self.assertEqual(side['picture'], {'A': 'P', 'B': 'R'}[side['screen']])
        original = self.retrieve('signature:C')
        self.assertEqual(original['artifact'], artifact)
        self.assertEqual(
            [item['artwork'] for item in original['originals']], ['p', 'r'],
        )
        self.assertEqual(self.live('C', 'P1', 'R1'), signed)

    def test_live_capture_pending_while_unreadable_and_retries(self):
        self.start_day()
        p = self.show('A', 'P', 'P1')
        self.show('B', 'R', 'R1')
        expect(self.control, '/device/readability', body={'screen': 'B', 'readable': False})
        pending = self.live('hold', 'P1', 'R1', status=202)
        self.assertEqual(pending, {'capture': 'hold', 'state': 'pending', 'artifact': None})
        self.retrieve('signature:hold', status=404)
        expect(self.control, '/device/readability', body={'screen': 'B', 'readable': True})
        signed = self.live('hold', 'P1', 'R1')['artifact']
        self.assertEqual([(side['picture'], side['occurrence']) for side in signed['origins']], [
            ('P', p['occurrence']), ('R', 1),
        ])

    def test_live_capture_designated_occurrence_retired(self):
        self.start_day()
        self.show('A', 'P', 'P1')
        self.show('B', 'R', 'R1')
        self.show('A', 'X', 'X1')
        self.live('late', 'P1', 'R1', status=409)
        self.retrieve('signature:late', status=404)
        signed = self.live('late', 'X1', 'R1')
        self.assertEqual([side['picture'] for side in signed['artifact']['origins']], ['X', 'R'])

    def test_live_capture_same_picture_redisplay_is_new_occurrence(self):
        self.start_day()
        self.show('A', 'P', 'P1')
        self.show('B', 'R', 'R1')
        expect(self.control, '/device/reopen', body={'screen': 'A'})
        self.show('A', 'P', 'P2')
        self.live('p1-gone', 'P1', 'R1', status=409)
        signed = self.live('p1-gone', 'P2', 'R1')
        self.assertGreater(signed['artifact']['origins'][0]['occurrence'], 1)

    def test_live_capture_requires_designated_actions_together(self):
        self.start_day()
        p = self.show('A', 'P', 'P1')
        # R1 is a known, dispatched action that has not been displayed yet.
        self.dispatch('B', 'R', 'R1')
        waiting = self.live('half', 'P1', 'R1', status=202)
        self.assertEqual(waiting['state'], 'pending')
        self.show('B', 'R', 'R1')
        signed = self.live('half', 'P1', 'R1')['artifact']
        self.assertEqual([side['action'] for side in signed['origins']], ['P1', 'R1'])

    def test_live_capture_original_survives_later_changes(self):
        self.start_day()
        self.show('A', 'P', 'P1')
        self.show('B', 'R', 'R1')
        signed = self.live('C', 'P1', 'R1')
        self.show('A', 'X', 'X1')
        self.show('B', 'Q', 'Q1')
        self.assertEqual(self.live('C', 'P1', 'R1'), signed)
        expect(self.control, '/device/reopen', body={'screen': 'A'})
        self.assertEqual(self.live('C', 'P1', 'R1'), signed)
        closed = expect(self.control, '/close', body={'session': 'summer'})
        self.assertEqual(closed['signatures'], ['signature:C'])
        self.assertEqual(self.live('C', 'P1', 'R1'), signed)

    def test_live_capture_cross_entry_number_conflict(self):
        self.start_day()
        self.show('A', 'P', 'P1')
        self.show('B', 'R', 'R1')
        self.sign('shared')
        self.live('shared', 'P1', 'R1', status=409)

    def test_live_capture_conflicts_and_validation(self):
        self.start_day()
        self.show('A', 'P', 'P1')
        self.show('B', 'R', 'R1')
        first = self.live('mixed', 'P1', 'R1')
        self.sign('mixed', 'A', 'B', status=409)
        self.live('mixed', 'R1', 'P1', status=409)
        self.live('mixed', 'P1', 'R1', session='autumn', status=409)
        self.live('unknown-action', 'P1', 'absent', status=404)
        self.live('unknown-session', 'P1', 'R1', session='absent', status=404)
        self.live('same-action', 'P1', 'P1', status=409)
        self.live('wrong-screen', 'R1', 'P1', status=409)
        self.live('', 'P1', 'R1', status=422)
        expect(self.signer, '/live-capture', body={
            'capture': 'missing', 'session': 'summer', 'left_action': 'P1',
        }, status=422)
        self.assertEqual(self.live('mixed', 'P1', 'R1'), first)

    def test_live_capture_after_close_and_restart(self):
        self.start_day()
        expect(self.control, '/device/reopen', body={'screen': 'A'})
        expect(self.control, '/device/reopen', body={'screen': 'B'})
        self.show('A', 'X', 'closing-x')
        self.show('B', 'Q', 'closing-q')
        signed = self.live('closed-piece', 'closing-x', 'closing-q')
        closed = expect(self.control, '/close', body={'session': 'summer'})
        self.assertEqual(closed['signatures'], ['signature:closed-piece'])
        self.restart_signer()
        self.assertEqual(self.live('closed-piece', 'closing-x', 'closing-q'), signed)
        manifest = self.retrieve(closed['number'])
        self.assertEqual(manifest['closeout']['signatures'], ['signature:closed-piece'])

    def test_live_capture_after_close_rejects_new_number(self):
        self.start_day()
        self.show('A', 'P', 'P1')
        self.show('B', 'R', 'R1')
        expect(self.control, '/close', body={'session': 'summer'})
        self.live('too-late', 'P1', 'R1', status=409)
        self.retrieve('signature:too-late', status=404)

    def test_live_capture_survives_observation_outage(self):
        self.start_day()
        p = self.show('A', 'P', 'P1')
        self.show('B', 'R', 'R1')
        with running('signer', db_path=self.program, source='http://127.0.0.1:1') as blind:
            pending = self.live('blind', 'P1', 'R1', status=202, base=blind)
            self.assertEqual(pending['state'], 'pending')
            self.retrieve('signature:blind', status=404)
        self.assertEqual(self.live('blind', 'P1', 'R1')['state'], 'issued')

    def test_live_capture_pending_then_retire_after_observation(self):
        self.start_day()
        self.show('A', 'P', 'P1')
        self.show('B', 'R', 'R1')
        with ThreadPoolExecutor(max_workers=1) as pool, self.gates.hold(
            ('after', 'A'), ('after', 'B'), ('before', 'A'),
        ) as (first, middle, last):
            future = pool.submit(self.live, 'racing', 'P1', 'R1', status=409)
            first.wait()
            first.release.set()
            middle.wait()
            middle.release.set()
            last.wait()
            self.show('A', 'X', 'X1')
            last.release.set()
            result = future.result(timeout=20)
        self.assertEqual(result['error'], 'designated_occurrence_retired')
        self.retrieve('signature:racing', status=404)
