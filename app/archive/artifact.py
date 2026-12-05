import json
from dataclasses import dataclass

from app.archive.provenance import ArtifactOrigin


@dataclass(frozen=True)
class Artifact:
    number: str
    capture: str
    session: str
    origins: list[ArtifactOrigin]

    def payload(self):
        return {
            'number': self.number,
            'capture': self.capture,
            'session': self.session,
            'origins': [origin.payload() for origin in self.origins],
        }


def store_artifact(db, artifact):
    db.execute(
        'INSERT INTO artifacts(number, capture, session, origins) VALUES (?, ?, ?, ?)',
        (
            artifact.number, artifact.capture, artifact.session,
            json.dumps([origin.payload() for origin in artifact.origins]),
        ),
    )


def get_artifact(db, number):
    row = db.execute(
        'SELECT capture, session, origins FROM artifacts WHERE number = ?', (number,)
    ).fetchone()
    if row is None:
        raise LookupError('unknown_artifact')
    origins = [ArtifactOrigin(**entry) for entry in json.loads(row['origins'])]
    return Artifact(number, row['capture'], row['session'], origins)
