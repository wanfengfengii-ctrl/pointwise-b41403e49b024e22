from dataclasses import dataclass

from app.archive.artifact import Artifact, get_artifact
from app.archive.closeout import Closeout, get_closeout
from app.archive.provenance import load_original


@dataclass(frozen=True)
class ArtifactResult:
    artifact: Artifact
    originals: list[dict]

    def payload(self):
        return {'artifact': self.artifact.payload(), 'originals': self.originals}


@dataclass(frozen=True)
class CloseoutResult:
    closeout: Closeout


def retrieve(db, number, *, with_originals=True):
    if number.startswith('signature:'):
        artifact = get_artifact(db, number)
        originals = []
        if with_originals:
            originals = [load_original(db, origin) for origin in artifact.origins]
        return ArtifactResult(artifact, originals)
    if number.startswith('close:'):
        return CloseoutResult(get_closeout(db, number))
    raise LookupError('unknown_number')
