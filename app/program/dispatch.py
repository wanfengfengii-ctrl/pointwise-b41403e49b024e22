import json
from dataclasses import asdict, dataclass, replace

from app.program.playlist import PlanEntry, get_plan_entry
from app.program.session import Conflict, get_session, identifier


@dataclass(frozen=True)
class TurnRequest:
    action: str
    state: str
    target: PlanEntry


def get_turn(db, action):
    row = db.execute('SELECT state, target FROM turns WHERE action = ?', (action,)).fetchone()
    if row is None:
        raise LookupError('unknown_action')
    return TurnRequest(action, row['state'], PlanEntry(**json.loads(row['target'])))


def turn(db, session, screen, item, action):
    identifier(action)
    identifier(session)
    identifier(screen)
    if type(item) is not int or item <= 0:
        raise ValueError('invalid_plan_item')
    with db:
        db.execute('BEGIN IMMEDIATE')
        show = get_session(db, session)
        if show.state != 'open':
            raise Conflict('session_not_open')
        try:
            previous = get_turn(db, action)
        except LookupError:
            previous = None
        if previous is not None:
            target = previous.target
            if (target.session, target.screen, target.item) != (session, screen, item):
                raise Conflict('action_conflict')
            return previous
        target = get_plan_entry(db, session, screen, item)
        db.execute(
            "INSERT INTO turns(action, state, target) VALUES (?, 'queued', ?)",
            (action, json.dumps(asdict(target))),
        )
        return TurnRequest(action, 'queued', target)


def mark_dispatched(db, action):
    with db:
        db.execute('BEGIN IMMEDIATE')
        request = get_turn(db, action)
        if request.state == 'dispatched':
            return request
        if get_session(db, request.target.session).state != 'open':
            raise Conflict('session_not_open')
        db.execute("UPDATE turns SET state = 'dispatched' WHERE action = ?", (action,))
        return replace(request, state='dispatched')
