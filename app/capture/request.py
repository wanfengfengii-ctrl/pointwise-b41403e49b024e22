from app.archive.retrieve import retrieve
from app.capture.corroborate import corroborate
from app.capture.issue import issue
from app.capture.status import bind_pending
from app.program.session import identifier


def capture(db, source, number, left, right):
    identifier(number)
    identifier(left)
    identifier(right)
    if left == right:
        raise ValueError('distinct_screens_required')
    record = bind_pending(db, number, left, right)
    if record.artifact is None:
        evidence = corroborate(source, left, right)
        record = issue(db, number, evidence)
    artifact = None
    if record.artifact is not None:
        artifact = retrieve(db, record.artifact, with_originals=False).artifact
    return {'capture': number, 'state': record.state, 'artifact': artifact}
