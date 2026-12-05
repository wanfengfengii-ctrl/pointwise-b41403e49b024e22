import base64
from copy import deepcopy

from examples.demo import expect, png
from tests.support import ExhibitionTest


class CloseoutTests(ExhibitionTest):
    def test_t8_original_signature_after_close_and_restart(self):
        day = self.start_day()
        self.show('A', 'P', 'p-o')
        self.show('B', 'R', 'r-o')
        first = self.sign('first')
        self.show('A', 'X', 'x-o')
        self.show('B', 'Q', 'q-o')
        second = self.sign('second')
        closed = expect(self.control, '/close', body={'session': 'summer'})
        numbers = [first['artifact']['number'], second['artifact']['number']]
        self.assertEqual(closed['signatures'], numbers)
        self.assertEqual(expect(self.control, '/close', body={'session': 'summer'}), closed)
        self.restart_signer()
        self.assertEqual(self.sign('first'), first)
        self.assertEqual(self.retrieve(closed['number'])['closeout'], closed)
        self.sign('first', 'B', 'A', status=409)
        expect(self.control, '/turn', body={
            'session': 'summer', 'screen': 'A', 'item': day['entries'][0]['item'], 'action': 'after-close',
        }, status=409)
        self.assertEqual(self.sign('after-close')['state'], 'pending')
        self.retrieve('signature:after-close', status=404)
        self.assertEqual(self.sign('first'), first)

    def test_t8_revision_origin(self):
        day = self.start_day()
        first_p = self.show('A', 'P', 'original-p')
        self.show('B', 'R', 'original-r')
        artifact = self.sign('origin')['artifact']
        revised = base64.b64encode(png(360, 240, (13, 53, 155))).decode('ascii')
        expect(self.control, '/artwork', body={'artwork': 'revised-p', 'data': revised, 'size': [360, 240]})
        draft = deepcopy(day['drafts']['left'])
        draft['pages'][0]['artwork'] = 'revised-p'
        expect(self.control, '/draft', body=draft)
        version = expect(self.control, '/publish', body={'draft': 'left'})['revision']
        queues = deepcopy(day['queues'])
        queues['A'][0]['revision'] = version
        day['entries'] = expect(self.control, '/plan', body={'session': 'summer', 'queues': queues})['entries']
        displayed = self.show('A', 'P', 'revised-p')
        self.assertEqual(displayed['revision'], version)
        self.assertGreater(displayed['occurrence'], first_p['occurrence'])
        expect(self.control, '/close', body={'session': 'summer'})
        self.restart_signer()
        retained = self.retrieve(artifact['number'])
        origin = retained['artifact']['origins'][0]
        self.assertEqual(origin['revision'], first_p['revision'])
        self.assertEqual(origin['occurrence'], first_p['occurrence'])
        self.assertEqual(retained['originals'][0]['data'], day['artworks']['p']['data'])
        self.assertNotEqual(retained['originals'][0]['data'], revised)

    def test_t8_manifest_snapshot(self):
        self.start_day()
        self.show('A', 'P', 'summer-p')
        self.show('B', 'R', 'summer-r')
        summer = self.sign('summer-piece')['artifact']
        closed_summer = expect(self.control, '/close', body={'session': 'summer'})
        self.start_day('autumn')
        self.show('A', 'X', 'autumn-x')
        self.show('B', 'Q', 'autumn-q')
        autumn = self.sign('autumn-piece')['artifact']
        closed_autumn = expect(self.control, '/close', body={'session': 'autumn'})
        self.assertEqual(self.retrieve(closed_summer['number'])['closeout']['signatures'], [summer['number']])
        self.assertEqual(self.retrieve(closed_autumn['number'])['closeout']['signatures'], [autumn['number']])
        self.assertEqual(self.retrieve(summer['number'])['artifact'], summer)

    def test_t8_unknown_number(self):
        self.start_day()
        expect(self.control, '/close', body={'session': 'absent'}, status=404)
        for number in ('absent', 'signature:absent', 'close:absent'):
            with self.subTest(number=number):
                self.retrieve(number, status=404)
