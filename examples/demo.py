import base64
import json
import struct
import threading
import zlib
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener

from app.program.http import create_server


def request(base, path, *, query=None, body=None):
    if query is not None:
        path += '?' + urlencode(query)
    data = None if body is None else json.dumps(body).encode('utf-8')
    message = Request(base + path, data=data, headers={'Content-Type': 'application/json'})
    try:
        response = build_opener(ProxyHandler({})).open(message, timeout=20)
    except HTTPError as error:
        response = error
    with response:
        return response.code, json.load(response)


def expect(base, path, *, query=None, body=None, status=200):
    actual, payload = request(base, path, query=query, body=body)
    if actual != status:
        raise AssertionError(f'{path} returned {actual}, expected {status}: {payload!r}')
    return payload


@contextmanager
def running(role, **options):
    with create_server(role, **options) as server:
        worker = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.05})
        worker.start()
        try:
            yield f'http://127.0.0.1:{server.server_port}'
        finally:
            server.shutdown()
            worker.join()


def png(width, height, rgb):
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))

    header = struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)
    scanline = b'\x00' + bytes(rgb) * width
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header)
            + chunk(b'IDAT', zlib.compress(scanline * height)) + chunk(b'IEND', b''))


def prepare(control, session='summer'):
    sample = json.loads(Path(__file__).with_name('day.json').read_text(encoding='utf-8'))
    sizes = {entry['screen']: entry['size'] for entry in sample['screens']}
    queues = {}
    artworks = {}
    drafts = {}
    for edition in sample['editions']:
        screen = edition['screen']
        pages = []
        for picture in edition['pictures']:
            artwork = picture['artwork']
            data = base64.b64encode(png(*picture['size'], picture['rgb'])).decode('ascii')
            artworks[artwork] = expect(control, '/artwork', body={
                'artwork': artwork, 'size': picture['size'], 'data': data,
            })
            pages.append({'picture': picture['picture'], 'artwork': artwork, 'screens': {screen: sizes[screen]}})
        draft = edition['draft']
        drafts[draft] = expect(control, '/draft', body={'draft': draft, 'pages': pages})
        proof = expect(control, '/proof', query={'draft': draft})
        if not proof['accepted'] or proof['errors']:
            raise AssertionError(f'Invalid sample draft: {proof!r}')
        published = expect(control, '/publish', body={'draft': draft})
        queues[screen] = [{'revision': published['revision'], 'picture': page['picture']} for page in pages]
    expect(control, '/session', body={'session': session, 'screens': sample['screens']})
    entries = expect(control, '/plan', body={'session': session, 'queues': queues})['entries']
    return {'session': session, 'entries': entries, 'queues': queues, 'artworks': artworks, 'drafts': drafts}


def dispatch_picture(control, day, screen, picture, action):
    entry = next(item for item in day['entries'] if (item['screen'], item['picture']) == (screen, picture))
    expect(control, '/turn', body={
        'session': day['session'], 'screen': screen, 'item': entry['item'], 'action': action,
    })
    return expect(control, '/dispatch', body={'action': action})


def show_picture(control, day, screen, picture, action):
    dispatch_picture(control, day, screen, picture, action)
    return expect(control, '/present', body={'screen': screen, 'action': action})


def _run_day(control, signer):
    day = prepare(control)
    expect(control, '/open', body={'session': day['session']})
    left = show_picture(control, day, 'A', 'P', 'a-p')
    right = show_picture(control, day, 'B', 'R', 'b-r')
    signed = expect(signer, '/capture', body={'capture': 'sample', 'left': 'A', 'right': 'B'})
    if signed['state'] != 'issued':
        raise AssertionError(f'Expected a signature: {signed!r}')
    artifact = signed['artifact']
    closed = expect(control, '/close', body={'session': day['session']})
    manifest = expect(signer, '/retrieve', query={'number': closed['number']})['closeout']
    original = expect(signer, '/retrieve', query={'number': artifact['number']})

    expected = {
        'P': {'x': 150, 'y': 0, 'width': 1620, 'height': 1080},
        'R': {'x': 0, 'y': 240, 'width': 1080, 'height': 1440},
    }
    planned = {item['picture']: item['viewport'] for item in day['entries'] if item['picture'] in expected}
    claimed = {item['picture']: item['viewport'] for item in original['artifact']['origins']}
    if planned != expected or claimed != expected:
        raise AssertionError(f'Unexpected plan or archived rectangles: {planned!r}, {claimed!r}')
    if manifest['signatures'] != [artifact['number']] or original['artifact'] != artifact:
        raise AssertionError('Closeout and original signature disagree')
    if [item['occurrence'] for item in artifact['origins']] != [
        left['presentation']['occurrence'], right['presentation']['occurrence'],
    ]:
        raise AssertionError('Signature does not identify the confirmed occurrences')
    for item in original['originals']:
        if item['data'] != day['artworks'][item['artwork']]['data']:
            raise AssertionError('Original image bytes differ from the upload')
    print('POINTWISE_SCENARIO ' + json.dumps({
        'case_id': 'T1.screen_fit',
        'input': {'P': [[1200, 800], [1920, 1080]], 'R': [[900, 1200], [1080, 1920]]},
        'expected': expected,
        'actual': planned,
        'downstream_expected': expected,
        'downstream_actual': claimed,
        'code_paths': ['app/edition/fit.py', 'app/program/playlist.py', 'app/archive/provenance.py'],
        'oracle': 'Hand calculation: P is height limited at 1080; R is width limited at 1080. Center the remaining 300 horizontal and 480 vertical pixels respectively.',
    }, ensure_ascii=False))
    print(json.dumps({'issued': artifact, 'closeout': manifest}, ensure_ascii=False))


def main():
    with TemporaryDirectory(prefix='qinghe-demo-') as directory:
        program = Path(directory) / 'exhibition.sqlite'
        screens = Path(directory) / 'screens.sqlite'
        with running('control', db_path=program, display_path=screens) as control:
            with running('observer', display_path=screens) as observer:
                with running('signer', db_path=program, source=observer) as signer:
                    _run_day(control, signer)


if __name__ == '__main__':
    main()
