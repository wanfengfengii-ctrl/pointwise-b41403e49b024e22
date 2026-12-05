from app.archive.closeout import freeze_closeout, get_closeout
from app.program.session import get_session, mark_closed


def close(db, session):
    with db:
        db.execute('BEGIN IMMEDIATE')
        show = get_session(db, session)
        if show.closeout is not None:
            return get_closeout(db, show.closeout)
        closeout = freeze_closeout(db, session)
        mark_closed(db, session, closeout.number)
        return closeout
