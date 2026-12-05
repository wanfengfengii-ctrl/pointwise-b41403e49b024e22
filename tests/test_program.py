from copy import deepcopy

from examples.demo import expect
from tests.support import ExhibitionTest


class ProgramTests(ExhibitionTest):
    def test_t1_prepare(self):
        day = self.start_day(opened=False)
        self.assertEqual(
            [(e['screen'], e['position'], e['picture'], e['artwork']) for e in day['entries']],
            [('A', 0, 'P', 'p'), ('A', 1, 'X', 'x'), ('B', 0, 'R', 'r'), ('B', 1, 'Q', 'q')],
        )
        planned = expect(self.control, '/session', query={'session': 'summer'})
        self.assertEqual(planned['state'], 'planned')
        for entry in day['entries']:
            revision = expect(self.control, '/revision', query={'revision': entry['revision']})
            pictures = {page['picture']: page['artwork'] for page in revision['pages']}
            self.assertEqual(pictures[entry['picture']], entry['artwork'])

    def test_t1_screen_fit(self):
        day = self.start_day()
        by_picture = {entry['picture']: entry for entry in day['entries']}
        p = {'x': 150, 'y': 0, 'width': 1620, 'height': 1080}
        r = {'x': 0, 'y': 240, 'width': 1080, 'height': 1440}
        self.assertEqual(by_picture['P']['viewport'], p)
        self.assertEqual(by_picture['R']['viewport'], r)
        self.assertEqual(self.dispatch('A', 'P', 'p-fit')['target']['viewport'], p)
        self.assertEqual(self.show('B', 'R', 'r-fit')['viewport'], r)

    def test_t1_atomic_plan(self):
        day = self.start_day()
        for fault in ('screen', 'revision', 'picture'):
            with self.subTest(fault=fault):
                queues = deepcopy(day['queues'])
                queues['A'].reverse()
                if fault == 'screen':
                    queues['Z'] = queues.pop('B')
                elif fault == 'revision':
                    queues['B'][0]['revision'] = 9999
                else:
                    queues['B'][0]['picture'] = 'missing'
                expect(self.control, '/plan', body={'session': 'summer', 'queues': queues}, status=422)
                saved = expect(self.control, '/plan', query={'session': 'summer'})['entries']
                self.assertEqual(saved, day['entries'])

    def test_t2_missing_artwork_preserves_fixed_edition(self):
        day = self.start_day(opened=False)
        draft = deepcopy(day['drafts']['right'])
        draft['pages'][1]['artwork'] = 'not-uploaded'
        expect(self.control, '/draft', body=draft)
        failed = expect(self.control, '/publish', body={'draft': 'right'}, status=422)
        self.assertIsNone(failed['revision'])
        self.assertEqual(failed['proof']['errors'], [{'picture': 'Q', 'error': 'missing_artwork'}])
        saved = expect(self.control, '/plan', query={'session': 'summer'})['entries']
        self.assertEqual(saved, day['entries'])
        q = next(item for item in saved if item['picture'] == 'Q')
        old_revision = expect(self.control, '/revision', query={'revision': q['revision']})
        old_page = next(page for page in old_revision['pages'] if page['picture'] == 'Q')
        self.assertEqual(old_page['artwork'], 'q')
        self.assertEqual(expect(self.control, '/artwork', query={'artwork': 'q'}), day['artworks']['q'])

    def test_t2_invalid_size(self):
        day = self.start_day(opened=False)
        for size in (None, [True, 1080], [1920, 1080.5], [0, 1080], [1920], [-5, 3]):
            with self.subTest(size=size):
                draft = deepcopy(day['drafts']['left'])
                draft['pages'][0]['screens']['A'] = size
                expect(self.control, '/draft', body=draft)
                refused = expect(self.control, '/publish', body={'draft': 'left'}, status=422)
                self.assertIsNone(refused['revision'])
                self.assertIn('invalid_dimensions', [item['error'] for item in refused['proof']['errors']])
        unchanged = expect(self.control, '/plan', query={'session': 'summer'})['entries']
        self.assertEqual(unchanged, day['entries'])
