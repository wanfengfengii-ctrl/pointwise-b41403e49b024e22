from app.archive.artifact import Artifact, store_artifact
from app.archive.catalog import record_signature
from app.archive.provenance import freeze_origin
from app.capture.corroborate import CommonVisibility
from app.capture.status import get_capture, mark_issued
from app.program.session import get_session


def issue(db, number, evidence: CommonVisibility | None):
    with db:
        db.execute('BEGIN IMMEDIATE')
        record = get_capture(db, number)
        if record.artifact is not None or evidence is None:
            return record
        left, right = evidence.left, evidence.right
        record.require_screens(left.screen, right.screen)
        if left.session != right.session:
            return record
        show = get_session(db, left.session)
        if show.state != 'open' or not {left.screen, right.screen} <= set(show.screens_by_name()):
            return record
        origins = [freeze_origin(db, observation) for observation in (left, right)]
        artifact = Artifact('signature:' + number, number, show.session, origins)
        store_artifact(db, artifact)
        record_signature(db, artifact)
        return mark_issued(db, number, artifact.number)
