from dataclasses import dataclass

from app.archive.artifact import Artifact


@dataclass(frozen=True)
class CatalogEntry:
    sequence: int
    session: str
    signature: str


def record_signature(db, artifact: Artifact):
    cursor = db.execute(
        'INSERT INTO catalog(session, signature) VALUES (?, ?)', (artifact.session, artifact.number)
    )
    return CatalogEntry(cursor.lastrowid, artifact.session, artifact.number)


def list_session_signatures(db, session):
    rows = db.execute(
        'SELECT sequence, signature FROM catalog WHERE session = ? ORDER BY sequence', (session,)
    )
    return [CatalogEntry(row['sequence'], session, row['signature']) for row in rows]
