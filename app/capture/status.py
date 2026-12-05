from dataclasses import dataclass

from app.program.session import Conflict


@dataclass(frozen=True)
class CaptureRecord:
    capture: str
    left: str
    right: str
    state: str
    artifact: str | None

    def require_screens(self, left, right):
        if (self.left, self.right) != (left, right):
            raise Conflict('capture_conflict')


@dataclass(frozen=True)
class CaptureBinding:
    capture: str
    left_screen: str
    right_screen: str
    kind: str
    session: str | None
    left_action: str | None
    right_action: str | None
    artifact: str | None


def get_capture_binding(db, number):
    row = db.execute(
        '''SELECT left_screen, right_screen, kind, session, left_action, right_action, artifact
           FROM captures WHERE capture = ?''',
        (number,),
    ).fetchone()
    if row is None:
        raise LookupError('unknown_capture')
    return CaptureBinding(
        number, row['left_screen'], row['right_screen'], row['kind'],
        row['session'], row['left_action'], row['right_action'], row['artifact'],
    )


def get_capture(db, number):
    binding = get_capture_binding(db, number)
    state = 'issued' if binding.artifact is not None else 'pending'
    return CaptureRecord(number, binding.left_screen, binding.right_screen, state, binding.artifact)


def bind_pending(db, number, left, right):
    with db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute(
            'SELECT kind, left_screen, right_screen FROM captures WHERE capture = ?', (number,)
        ).fetchone()
        if row is None:
            db.execute(
                "INSERT INTO captures(capture, left_screen, right_screen, kind) VALUES (?, ?, ?, 'witness')",
                (number, left, right),
            )
        elif row['kind'] != 'witness' or (row['left_screen'], row['right_screen']) != (left, right):
            raise Conflict('capture_conflict')
        record = get_capture(db, number)
        record.require_screens(left, right)
        return record


def mark_issued(db, number, artifact):
    update = db.execute(
        'UPDATE captures SET artifact = ? WHERE capture = ? AND artifact IS NULL', (artifact, number)
    )
    if update.rowcount != 1:
        raise Conflict('capture_already_issued')
    return get_capture(db, number)
