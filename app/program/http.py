import argparse
import base64
import binascii
import json
import sqlite3
from contextlib import closing
from dataclasses import asdict, is_dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from app.archive.retrieve import retrieve
from app.capture.live import live_capture
from app.capture.request import capture
from app.capture.status import get_capture
from app.display.device import reopen_device, set_readable
from app.display.observation import observe_state, sample_payload
from app.display.present import present
from app.display.receipts import get_receipt
from app.edition.artwork import get_artwork, store_artwork
from app.edition.proof import review_draft
from app.edition.publish import publish
from app.edition.revisions import get_revision, load_draft, save_draft
from app.program.close import close
from app.program.dispatch import get_turn, mark_dispatched, turn
from app.program.playlist import list_plan, plan
from app.program.session import (
    Conflict, get_session, identifier, open_session, register_session, screen_registered,
)


_PROGRAM_SCHEMA = '''
CREATE TABLE IF NOT EXISTS artworks (
    artwork TEXT PRIMARY KEY, width TEXT NOT NULL, height TEXT NOT NULL, data BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS drafts (draft TEXT PRIMARY KEY, pages TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS revisions (
    revision INTEGER PRIMARY KEY AUTOINCREMENT, draft TEXT NOT NULL REFERENCES drafts(draft),
    pages TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    session TEXT PRIMARY KEY, screens TEXT NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('registered', 'planned', 'open', 'closed')),
    closeout TEXT UNIQUE REFERENCES closeouts(number)
);
CREATE TABLE IF NOT EXISTS plan_entries (
    item INTEGER PRIMARY KEY AUTOINCREMENT, session TEXT NOT NULL REFERENCES sessions(session),
    screen TEXT NOT NULL, position INTEGER NOT NULL, target TEXT NOT NULL,
    UNIQUE(session, screen, position)
);
CREATE TABLE IF NOT EXISTS turns (
    action TEXT PRIMARY KEY, state TEXT NOT NULL CHECK(state IN ('queued', 'dispatched')),
    target TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS captures (
    capture TEXT PRIMARY KEY, left_screen TEXT NOT NULL, right_screen TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'witness' CHECK(kind IN ('witness', 'live')),
    session TEXT REFERENCES sessions(session),
    left_action TEXT, right_action TEXT,
    artifact TEXT UNIQUE REFERENCES artifacts(number), CHECK(left_screen <> right_screen)
);
CREATE TABLE IF NOT EXISTS artifacts (
    number TEXT PRIMARY KEY, capture TEXT NOT NULL UNIQUE REFERENCES captures(capture),
    session TEXT NOT NULL REFERENCES sessions(session), origins TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS catalog (
    sequence INTEGER PRIMARY KEY AUTOINCREMENT, session TEXT NOT NULL REFERENCES sessions(session),
    signature TEXT NOT NULL UNIQUE REFERENCES artifacts(number)
);
CREATE INDEX IF NOT EXISTS catalog_session_sequence ON catalog(session, sequence);
CREATE TABLE IF NOT EXISTS closeouts (
    number TEXT PRIMARY KEY, session TEXT NOT NULL UNIQUE REFERENCES sessions(session),
    signatures TEXT NOT NULL
);
'''

_DISPLAY_SCHEMA = '''
CREATE TABLE IF NOT EXISTS receipts (
    action TEXT PRIMARY KEY, screen TEXT NOT NULL, occurrence INTEGER NOT NULL,
    presentation TEXT NOT NULL, UNIQUE(screen, occurrence)
);
CREATE TABLE IF NOT EXISTS devices (
    screen TEXT PRIMARY KEY, epoch INTEGER NOT NULL, readable INTEGER NOT NULL,
    sequence INTEGER NOT NULL, current_action TEXT REFERENCES receipts(action)
);
'''


class MalformedRequest(Exception):
    pass


def _connect(path):
    db = sqlite3.connect(path, timeout=8)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys = ON')
    return db


def initialize(db_path=None, display_path=None):
    if db_path is not None and display_path is not None:
        if Path(db_path).resolve() == Path(display_path).resolve():
            raise ValueError('separate_storage_required')
    for path, schema in ((db_path, _PROGRAM_SCHEMA), (display_path, _DISPLAY_SCHEMA)):
        if path is not None:
            with closing(_connect(path)) as db, db:
                db.executescript('BEGIN IMMEDIATE;\n' + schema)
                if path == db_path:
                    _migrate_captures(db)


def _migrate_captures(db):
    columns = {row['name'] for row in db.execute('PRAGMA table_info(captures)')}
    additions = {
        'kind': "kind TEXT NOT NULL DEFAULT 'witness' CHECK(kind IN ('witness', 'live'))",
        'session': 'session TEXT REFERENCES sessions(session)',
        'left_action': 'left_action TEXT',
        'right_action': 'right_action TEXT',
    }
    for name, definition in additions.items():
        if name not in columns:
            db.execute('ALTER TABLE captures ADD COLUMN ' + definition)


def _json_default(value):
    if hasattr(value, 'payload'):
        return value.payload()
    if is_dataclass(value):
        return asdict(value)
    raise TypeError(f'Cannot encode {type(value).__name__}')


def _artwork_payload(artwork):
    return {
        'artwork': artwork.artwork,
        'size': artwork.size,
        'data': base64.b64encode(artwork.data).decode('ascii'),
    }


def _edition_route(db, method, path, fields):
    match method, path:
        case 'POST', '/artwork':
            try:
                data = base64.b64decode(fields['data'], validate=True)
            except (ValueError, TypeError, binascii.Error) as error:
                raise ValueError('invalid_artwork_base64') from error
            return 200, _artwork_payload(store_artwork(db, fields['artwork'], fields['size'], data))
        case 'GET', '/artwork':
            return 200, _artwork_payload(get_artwork(db, identifier(fields['artwork'])))
        case 'POST', '/draft':
            return 200, save_draft(db, fields['draft'], fields['pages'])
        case 'GET', '/draft':
            return 200, load_draft(db, identifier(fields['draft']))
        case 'GET', '/proof':
            return 200, review_draft(db, identifier(fields['draft']))
        case 'POST', '/publish':
            result = publish(db, identifier(fields['draft']))
            return (200 if result.proof.accepted else 422), result
        case 'GET', '/revision':
            revision = int(fields['revision'])
            if revision <= 0:
                raise ValueError('invalid_revision')
            return 200, get_revision(db, revision)
    raise LookupError('unknown_route')


def _program_route(db, method, path, fields):
    match method, path:
        case 'POST', '/session':
            return 200, register_session(db, fields['session'], fields['screens'])
        case 'GET', '/session':
            return 200, get_session(db, identifier(fields['session']))
        case 'POST', '/plan':
            return 200, {'entries': plan(db, identifier(fields['session']), fields['queues'])}
        case 'GET', '/plan':
            return 200, {'entries': list_plan(db, identifier(fields['session']))}
        case 'POST', '/open':
            return 200, open_session(db, identifier(fields['session']))
        case 'POST', '/turn':
            return 200, turn(db, fields['session'], fields['screen'], fields['item'], fields['action'])
        case 'GET', '/turn':
            return 200, get_turn(db, identifier(fields['action']))
        case 'POST', '/dispatch':
            return 200, mark_dispatched(db, identifier(fields['action']))
        case 'POST', '/close':
            return 200, close(db, identifier(fields['session']))
    raise LookupError('unknown_route')


def _display_route(db, device_db, method, path, fields):
    screen = identifier(fields['screen'])
    match method, path:
        case 'POST', '/present':
            return 200, present(db, device_db, screen, identifier(fields['action']))
        case 'GET', '/receipt':
            return 200, get_receipt(device_db, screen, identifier(fields['action']))
        case 'POST', '/device/reopen' | '/device/readability':
            if not screen_registered(db, screen):
                raise LookupError('unknown_screen')
            if path == '/device/reopen':
                reopen_device(device_db, screen)
                return 200, {'screen': screen, 'state': 'reopened'}
            state = set_readable(device_db, screen, fields['readable'])
            return 200, {'screen': screen, 'readable': state.readable}
    raise LookupError('unknown_route')


def _signer_route(db, source, method, path, fields):
    match method, path:
        case 'POST', '/capture':
            return 200, capture(db, source, fields['capture'], fields['left'], fields['right'])
        case 'POST', '/live-capture':
            try:
                args = (
                    fields['capture'], fields['session'],
                    fields['left_action'], fields['right_action'],
                )
            except KeyError as error:
                raise ValueError('missing_field:' + str(error.args[0])) from error
            result = live_capture(db, source, *args)
            return (202 if result['state'] == 'pending' else 200), result
        case 'GET', '/capture/status':
            return 200, get_capture(db, identifier(fields['capture']))
        case 'GET', '/retrieve':
            return 200, retrieve(db, identifier(fields['number']))
    raise LookupError('unknown_route')


class _ExhibitionServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port, role, db_path, display_path, source, observation_gate):
        self.role = role
        self.db_path = db_path
        self.display_path = display_path
        self.source = source
        self.observation_gate = observation_gate
        super().__init__(('127.0.0.1', port), _Handler)

    def route(self, method, path, fields):
        if (method, path) == ('GET', '/observe') and self.role in {'control', 'observer'}:
            screen = identifier(fields['screen'])
            if self.observation_gate is not None:
                self.observation_gate('before', screen)
            with closing(_connect(self.display_path)) as db:
                state = observe_state(db, screen)
            if self.observation_gate is not None:
                self.observation_gate('after', screen)
            return 200, {
                'sample': sample_payload(state.sample),
                'current_action': state.current_action,
                'confirmed': list(state.confirmed),
            }
        if self.role == 'observer':
            raise LookupError('unknown_route')
        with closing(_connect(self.db_path)) as db:
            if self.role == 'signer':
                return _signer_route(db, self.source, method, path, fields)
            if path in {'/artwork', '/draft', '/proof', '/publish', '/revision'}:
                return _edition_route(db, method, path, fields)
            if path in {'/present', '/receipt', '/device/reopen', '/device/readability'}:
                with closing(_connect(self.display_path)) as device_db:
                    return _display_route(db, device_db, method, path, fields)
            return _program_route(db, method, path, fields)


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def do_GET(self):
        self._serve('GET')

    def do_POST(self):
        self._serve('POST')

    def _fields(self, method, query):
        if method == 'GET':
            fields = parse_qs(query, keep_blank_values=True)
            if any(len(values) != 1 for values in fields.values()):
                raise MalformedRequest('duplicate_query_parameter')
            return {key: values[0] for key, values in fields.items()}
        length = self.headers.get('Content-Length', '')
        if not length.isascii() or not length.isdecimal():
            raise MalformedRequest('content_length_required')
        try:
            data = json.loads(self.rfile.read(int(length)))
        except (ValueError, UnicodeError) as error:
            raise MalformedRequest('invalid_json') from error
        if not isinstance(data, dict):
            raise MalformedRequest('json_object_required')
        return data

    def _serve(self, method):
        try:
            target = urlsplit(self.path)
            status, value = self.server.route(method, target.path, self._fields(method, target.query))
        except KeyError as error:
            status, value = 400, {'error': 'missing_field', 'field': str(error.args[0])}
        except MalformedRequest as error:
            status, value = 400, {'error': str(error)}
        except (Conflict, FileExistsError) as error:
            status, value = 409, {'error': str(error)}
        except LookupError as error:
            status, value = 404, {'error': str(error)}
        except (ValueError, OverflowError) as error:
            status, value = 422, {'error': str(error)}
        payload = json.dumps(value, default=_json_default, ensure_ascii=True).encode('utf-8')
        try:
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError):
            pass


def create_server(role, *, db_path=None, display_path=None, source=None, port=0, observation_gate=None):
    configured = (db_path is not None, display_path is not None, source is not None)
    required = {'control': (True, True, False), 'observer': (False, True, False), 'signer': (True, False, True)}
    if role not in required or configured != required[role]:
        raise ValueError('invalid_role_configuration')
    if role == 'signer':
        endpoint = urlsplit(source)
        if (endpoint.scheme != 'http' or endpoint.hostname != '127.0.0.1' or not endpoint.port
                or endpoint.username is not None or endpoint.path not in {'', '/'}
                or endpoint.query or endpoint.fragment):
            raise ValueError('invalid_observation_endpoint')
    initialize(db_path, display_path)
    return _ExhibitionServer(port, role, db_path, display_path, source, observation_gate)


def main():
    parser = argparse.ArgumentParser(description='Run a local exhibition service')
    parser.add_argument('role', choices=('control', 'observer', 'signer'))
    parser.add_argument('--db', type=Path)
    parser.add_argument('--display-db', type=Path)
    parser.add_argument('--source')
    parser.add_argument('--port', type=int, default=0)
    args = parser.parse_args()
    try:
        server = create_server(
            args.role, db_path=args.db, display_path=args.display_db, source=args.source, port=args.port,
        )
    except ValueError as error:
        parser.error(str(error))
    with server:
        print(f'http://127.0.0.1:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
