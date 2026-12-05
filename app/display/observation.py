import http.client
import json
from dataclasses import dataclass
from urllib.parse import urlencode
from urllib.request import ProxyHandler, build_opener

from app.display.present import get_current_presentation


@dataclass(frozen=True)
class Observation:
    screen: str
    session: str
    revision: int
    picture: str
    artwork: str
    viewport: dict
    occurrence: int | None


def observe(db, screen):
    actual = get_current_presentation(db, screen)
    if actual is None:
        return None
    return Observation(
        actual.screen, actual.session, actual.revision, actual.picture,
        actual.artwork, actual.viewport, actual.occurrence,
    )


def read_observation(source, screen):
    url = source.rstrip('/') + '/observe?' + urlencode({'screen': screen})
    try:
        with build_opener(ProxyHandler({})).open(url, timeout=15) as response:
            sample = json.load(response)['sample']
        if sample is None:
            return None
        occurrence = sample.get('occurrence')
        if occurrence is not None and (type(occurrence) is not int or occurrence <= 0):
            return None
        observation = Observation(
            sample['screen'], sample['session'], sample['revision'], sample['picture'],
            sample['artwork'], sample['viewport'], occurrence,
        )
    except (OSError, http.client.HTTPException, ValueError, TypeError, AttributeError, KeyError):
        return None
    if observation.screen != screen:
        return None
    if any(not isinstance(value, str) or not value for value in (
        observation.session, observation.picture, observation.artwork,
    )):
        return None
    if type(observation.revision) is not int or observation.revision <= 0:
        return None
    rectangle = observation.viewport
    if not isinstance(rectangle, dict) or set(rectangle) != {'x', 'y', 'width', 'height'}:
        return None
    if any(type(value) is not int or value < 0 for value in rectangle.values()):
        return None
    if min(rectangle['width'], rectangle['height']) == 0:
        return None
    return observation
