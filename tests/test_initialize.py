import base64
from copy import deepcopy

from app.program.http import initialize
from examples.demo import expect, png, running
from tests.support import ExhibitionTest


class InitializeTests(ExhibitionTest):
    def test_t1_repeat_init_preserves_user_work(self):
        day = self.start_day()
        original = self.show('A', 'P', 'p-persistent')
        self.show('B', 'R', 'r-persistent')
        signed = self.sign('persistent')
        updated = deepcopy(day['drafts']['left'])
        updated['pages'][0]['artwork'] = 'user-proof'
        new_image = {
            'artwork': 'user-proof', 'size': [3, 7],
            'data': base64.b64encode(png(3, 7, (2, 10, 255))).decode('ascii'),
        }
        expect(self.control, '/artwork', body=new_image)
        expect(self.control, '/draft', body=updated)
        initialize(self.program, self.screens)
        initialize(self.program, self.screens)
        self.restart_signer()
        with running('control', db_path=self.program, display_path=self.screens) as reopened:
            self.assertEqual(expect(reopened, '/draft', query={'draft': 'left'}), updated)
            self.assertEqual(expect(reopened, '/artwork', query={'artwork': 'user-proof'}), new_image)
            self.assertEqual(expect(reopened, '/plan', query={'session': 'summer'})['entries'], day['entries'])
            self.assertEqual(expect(reopened, '/receipt', query={
                'screen': 'A', 'action': 'p-persistent',
            })['presentation'], original)
            self.assertEqual(self.observe('A', reopened)['occurrence'], original['occurrence'])
            self.assertEqual(self.sign('persistent'), signed)
            self.assertEqual(self.show('A', 'X', 'after-init')['occurrence'], original['occurrence'] + 1)
