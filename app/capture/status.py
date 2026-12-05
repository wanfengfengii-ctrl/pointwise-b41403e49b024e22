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


def get_capture(db, number):
    row = db.execute(
        'SELECT left_screen, right_screen, artifact FROM captures WHERE capture = ?', (number,)
    ).fetchone()
    if row is None:
        raise LookupError('unknown_capture')
    artifact = row['artifact']
    state = 'issued' if artifact is not None else 'pending'
    return CaptureRecord(number, row['left_screen'], row['right_screen'], state, artifact)


def bind_pending(db, number, left, right):
    with db:
        db.execute('BEGIN IMMEDIATE')
        db.execute(
            '''INSERT INTO captures(capture, left_screen, right_screen) VALUES (?, ?, ?)
               ON CONFLICT(capture) DO NOTHING''',
            (number, left, right),
        )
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
