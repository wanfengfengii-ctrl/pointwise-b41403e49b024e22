import json
from dataclasses import dataclass

from app.archive.catalog import list_session_signatures


@dataclass(frozen=True)
class Closeout:
    number: str
    session: str
    signatures: list[str]


def freeze_closeout(db, session):
    number = 'close:' + session
    signatures = [entry.signature for entry in list_session_signatures(db, session)]
    db.execute(
        'INSERT INTO closeouts(number, session, signatures) VALUES (?, ?, ?)',
        (number, session, json.dumps(signatures)),
    )
    return Closeout(number, session, signatures)


def get_closeout(db, number):
    row = db.execute(
        'SELECT session, signatures FROM closeouts WHERE number = ?', (number,)
    ).fetchone()
    if row is None:
        raise LookupError('unknown_closeout')
    return Closeout(number, row['session'], json.loads(row['signatures']))
