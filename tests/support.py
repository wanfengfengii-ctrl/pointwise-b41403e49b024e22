import queue
import subprocess
import sys
import threading
import unittest
from collections import deque
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.demo import dispatch_picture, expect, prepare, running, show_picture


@dataclass
class SampleStep:
    phase: str
    screen: str
    reached: threading.Event = field(default_factory=threading.Event)
    release: threading.Event = field(default_factory=threading.Event)

    def wait(self):
        if not self.reached.wait(8):
            raise AssertionError(f'Observation did not reach {self.phase} for {self.screen}')


class SampleGates:
    def __init__(self):
        self._lock = threading.Lock()
        self._steps = deque()

    @contextmanager
    def hold(self, *positions):
        steps = [SampleStep(*position) for position in positions]
        with self._lock:
            if self._steps:
                raise RuntimeError('Observation gates already armed')
            self._steps.extend(steps)
        try:
            yield steps
        finally:
            with self._lock:
                self._steps.clear()
            for step in steps:
                step.release.set()

    def __call__(self, phase, screen):
        with self._lock:
            if not self._steps:
                return
            step = self._steps[0]
            if (step.phase, step.screen) != (phase, screen):
                return
            self._steps.popleft()
        step.reached.set()
        if not step.release.wait(15):
            raise TimeoutError(f'Observation gate expired for {screen}')


@contextmanager
def signer_process(program, source):
    root = Path(__file__).resolve().parent.parent
    argv = [
        sys.executable, '-B', '-m', 'app.program.http', 'signer',
        '--db', str(program), '--source', source, '--port', '0',
    ]
    with subprocess.Popen(argv, cwd=root, stdout=subprocess.PIPE, text=True) as process:
        ready = queue.Queue()
        reader = threading.Thread(target=lambda: ready.put(process.stdout.readline()), daemon=True)
        reader.start()
        try:
            try:
                endpoint = ready.get(timeout=10).strip()
            except queue.Empty as error:
                raise AssertionError('Signer did not report its endpoint') from error
            if not endpoint.startswith('http://127.0.0.1:'):
                raise AssertionError(f'Invalid signer endpoint: {endpoint!r}')
            yield process, endpoint
        finally:
            if process.poll() is None:
                process.kill()
            process.wait(timeout=8)
            reader.join(timeout=2)


class ExhibitionTest(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        root = Path(self.stack.enter_context(TemporaryDirectory(prefix='qinghe-test-')))
        self.program = root / 'exhibition.sqlite'
        self.screens = root / 'screens.sqlite'
        self.gates = SampleGates()
        self.control = self.stack.enter_context(running('control', db_path=self.program, display_path=self.screens))
        self.observer = self.stack.enter_context(running('observer', display_path=self.screens, observation_gate=self.gates))
        self.signer_context = self.stack.enter_context(ExitStack())
        self.restart_signer()

    def stop_signer(self):
        self.signer_context.close()

    def restart_signer(self):
        self.stop_signer()
        self.signer = self.signer_context.enter_context(running('signer', db_path=self.program, source=self.observer))

    def start_day(self, session='summer', *, opened=True):
        self.day = prepare(self.control, session)
        if opened:
            expect(self.control, '/open', body={'session': session})
        return self.day

    def show(self, screen, picture, action):
        return show_picture(self.control, self.day, screen, picture, action)['presentation']

    def dispatch(self, screen, picture, action):
        return dispatch_picture(self.control, self.day, screen, picture, action)

    def observe(self, screen, base=None):
        return expect(base or self.control, '/observe', query={'screen': screen})['sample']

    def sign(self, number, left='A', right='B', *, base=None, status=200):
        return expect(base or self.signer, '/capture', body={
            'capture': number, 'left': left, 'right': right,
        }, status=status)

    def retrieve(self, number, *, status=200):
        return expect(self.signer, '/retrieve', query={'number': number}, status=status)
