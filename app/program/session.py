import json
from dataclasses import dataclass

from app.edition.fit import validate_dimensions


class Conflict(Exception):
    pass


@dataclass(frozen=True)
class Session:
    session: str
    screens: list[dict]
    state: str
    closeout: str | None

    def screens_by_name(self):
        return {entry['screen']: entry['size'] for entry in self.screens}


def identifier(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError('invalid_identifier')
    return value


def get_session(db, session):
    row = db.execute(
        'SELECT screens, state, closeout FROM sessions WHERE session = ?', (session,)
    ).fetchone()
    if row is None:
        raise LookupError('unknown_session')
    return Session(session, json.loads(row['screens']), row['state'], row['closeout'])


def register_session(db, session, screens):
    identifier(session)
    if not isinstance(screens, list) or len(screens) != 2:
        raise ValueError('two_screens_required')
    normalized = []
    for entry in screens:
        if not isinstance(entry, dict):
            raise ValueError('invalid_screen')
        normalized.append({
            'screen': identifier(entry.get('screen')),
            'size': list(validate_dimensions(entry.get('size'))),
        })
    if normalized[0]['screen'] == normalized[1]['screen']:
        raise ValueError('distinct_screens_required')
    with db:
        db.execute('BEGIN IMMEDIATE')
        db.execute(
            '''INSERT INTO sessions(session, screens, state) VALUES (?, ?, 'registered')
               ON CONFLICT(session) DO NOTHING''',
            (session, json.dumps(normalized)),
        )
        saved = get_session(db, session)
        if saved.screens != normalized:
            raise Conflict('session_conflict')
        return saved


def screen_registered(db, screen):
    rows = db.execute('SELECT screens FROM sessions')
    return any(entry['screen'] == screen for row in rows for entry in json.loads(row['screens']))


def mark_planned(db, session):
    db.execute(
        "UPDATE sessions SET state = 'planned' WHERE session = ? AND state = 'registered'",
        (session,),
    )


def open_session(db, session):
    with db:
        db.execute('BEGIN IMMEDIATE')
        show = get_session(db, session)
        if show.state == 'open':
            return show
        if show.state != 'planned':
            raise Conflict('session_not_ready_to_open')
        db.execute("UPDATE sessions SET state = 'open' WHERE session = ?", (session,))
        return get_session(db, session)


def mark_closed(db, session, number):
    db.execute(
        "UPDATE sessions SET state = 'closed', closeout = ? WHERE session = ?",
        (number, session),
    )
