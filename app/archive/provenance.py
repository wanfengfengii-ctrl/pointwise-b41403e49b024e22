import base64
from dataclasses import asdict, dataclass

from app.edition.artwork import get_artwork
from app.edition.fit import fit_viewport
from app.edition.revisions import get_revision


@dataclass(frozen=True)
class ArtifactOrigin:
    screen: str
    revision: int
    picture: str
    artwork: str
    viewport: dict
    occurrence: int


def freeze_origin(db, observation):
    revision = get_revision(db, observation.revision)
    page = revision.page(observation.picture)
    target = page['screens'].get(observation.screen)
    if target is None or observation.artwork != page['artwork']:
        raise ValueError('observation_origin_mismatch')
    if observation.viewport != asdict(fit_viewport(page['source_size'], target)):
        raise ValueError('observation_viewport_mismatch')
    occurrence = observation.occurrence
    if type(occurrence) is not int or occurrence <= 0:
        raise ValueError('invalid_occurrence')
    return ArtifactOrigin(
        observation.screen, revision.revision, observation.picture,
        page['artwork'], observation.viewport, occurrence,
    )


def load_original(db, origin):
    artwork = get_artwork(db, origin.artwork)
    return {
        'screen': origin.screen,
        'artwork': artwork.artwork,
        'size': artwork.size,
        'data': base64.b64encode(artwork.data).decode('ascii'),
    }
