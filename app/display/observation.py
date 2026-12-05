import http.client
import json
from dataclasses import dataclass, field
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


@dataclass(frozen=True)
class ScreenState:
    """Live screen state gathered from the read-only observation endpoint.

    ``sample`` is the readable current display (``None`` when blank or
    unreadable), ``current_action`` is the device's confirmed current action
    (retained while the screen is merely unreadable, cleared on reopen),
    ``confirmed`` lists every action ever confirmed on the screen, and
    ``reachable`` says whether the endpoint answered at all.
    """

    sample: Observation | None
    current_action: str | None = None
    confirmed: tuple = field(default=())
    reachable: bool = True


def confirmed_actions(db, screen):
    rows = db.execute(
        'SELECT action FROM receipts WHERE screen = ? ORDER BY occurrence', (screen,)
    ).fetchall()
    return [row['action'] for row in rows]


def observe_state(db, screen):
    device = db.execute(
        'SELECT current_action, readable FROM devices WHERE screen = ?', (screen,)
    ).fetchone()
    current = None if device is None else device['current_action']
    readable = True if device is None else bool(device['readable'])
    sample = None
    if readable:
        actual = get_current_presentation(db, screen)
        if actual is not None:
            sample = Observation(
                actual.screen, actual.session, actual.revision, actual.picture,
                actual.artwork, actual.viewport, actual.occurrence,
            )
    return ScreenState(sample, current, tuple(confirmed_actions(db, screen)), True)


def observe(db, screen):
    return observe_state(db, screen).sample


def sample_payload(sample):
    """The stable ``/observe`` sample shape (none of the state extensions)."""
    if sample is None:
        return None
    return {
        'screen': sample.screen,
        'session': sample.session,
        'revision': sample.revision,
        'picture': sample.picture,
        'artwork': sample.artwork,
        'viewport': sample.viewport,
        'occurrence': sample.occurrence,
    }


def read_observation(source, screen):
    return read_screen_state(source, screen).sample


def read_screen_state(source, screen):
    url = source.rstrip('/') + '/observe?' + urlencode({'screen': screen})
    try:
        with build_opener(ProxyHandler({})).open(url, timeout=15) as response:
            payload = json.load(response)
    except (OSError, http.client.HTTPException, ValueError, TypeError, AttributeError, KeyError):
        return ScreenState(None, None, (), False)
    if not isinstance(payload, dict):
        return ScreenState(None, None, (), False)
    current = payload.get('current_action')
    if current is not None and (not isinstance(current, str) or not current):
        return ScreenState(None, None, (), False)
    confirmed = payload.get('confirmed', ())
    if confirmed is None:
        confirmed = ()
    if not isinstance(confirmed, (list, tuple)) or any(
        not isinstance(value, str) or not value for value in confirmed
    ):
        return ScreenState(None, None, (), False)
    sample = payload.get('sample')
    observation = None
    if sample is not None:
        observation = _parse_sample(sample)
        if observation is None or observation.screen != screen:
            return ScreenState(None, None, (), False)
    return ScreenState(observation, current, tuple(confirmed), True)


def _parse_sample(sample):
    if not isinstance(sample, dict):
        return None
    try:
        observation = Observation(
            sample['screen'], sample['session'], sample['revision'], sample['picture'],
            sample['artwork'], sample['viewport'], sample.get('occurrence'),
        )
    except (TypeError, AttributeError, KeyError):
        return None
    occurrence = observation.occurrence
    if occurrence is not None and (type(occurrence) is not int or occurrence <= 0):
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
