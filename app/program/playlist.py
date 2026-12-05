import json
from dataclasses import asdict, dataclass

from app.edition.fit import fit_viewport
from app.edition.revisions import get_revision
from app.program.session import Conflict, get_session


@dataclass(frozen=True)
class PlanEntry:
    item: int
    session: str
    screen: str
    position: int
    revision: int
    picture: str
    artwork: str
    viewport: dict


def _entry(row):
    return PlanEntry(
        row['item'], row['session'], row['screen'], row['position'], **json.loads(row['target'])
    )


def get_plan_entry(db, session, screen, item):
    if type(item) is not int or item <= 0:
        raise ValueError('invalid_plan_item')
    row = db.execute(
        'SELECT * FROM plan_entries WHERE session = ? AND screen = ? AND item = ?',
        (session, screen, str(item)),
    ).fetchone()
    if row is None:
        raise LookupError('unknown_plan_item')
    return _entry(row)


def list_plan(db, session):
    get_session(db, session)
    rows = db.execute('SELECT * FROM plan_entries WHERE session = ? ORDER BY item', (session,))
    return [_entry(row) for row in rows]


def _resolve_page(db, screen, size, ref):
    if not isinstance(ref, dict):
        raise ValueError('invalid_page_reference')
    revision, picture = ref.get('revision'), ref.get('picture')
    if type(revision) is not int or revision <= 0 or not isinstance(picture, str):
        raise ValueError('invalid_page_reference')
    try:
        page = get_revision(db, str(revision)).page(picture)
    except LookupError as error:
        raise ValueError(error.args[0]) from error
    if page['screens'].get(screen) != size:
        raise ValueError('screen_size_not_in_revision')
    return {
        'revision': revision,
        'picture': picture,
        'artwork': page['artwork'],
        'viewport': asdict(fit_viewport(page['source_size'], size)),
    }


def plan(db, session, queues):
    with db:
        db.execute('BEGIN IMMEDIATE')
        show = get_session(db, session)
        if show.state == 'closed':
            raise Conflict('session_closed')
        screens = show.screens_by_name()
        if not isinstance(queues, dict) or set(queues) != set(screens):
            raise ValueError('queue_screens_must_match_session')
        resolved = []
        for screen, size in screens.items():
            if not isinstance(queues[screen], list) or not queues[screen]:
                raise ValueError('nonempty_queue_required')
            for position, ref in enumerate(queues[screen]):
                target = _resolve_page(db, screen, size, ref)
                resolved.append((session, screen, position, json.dumps(target)))
        db.execute('DELETE FROM plan_entries WHERE session = ?', (session,))
        db.executemany(
            'INSERT INTO plan_entries(session, screen, position, target) VALUES (?, ?, ?, ?)',
            resolved,
        )
        from app.program.session import mark_planned

        mark_planned(db, session)
        return list_plan(db, session)
