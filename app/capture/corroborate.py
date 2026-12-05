from dataclasses import dataclass

from app.display.observation import Observation, read_observation


@dataclass(frozen=True)
class CommonVisibility:
    left: Observation
    right: Observation


def corroborate(source, left, right):
    first = read_observation(source, left)
    if first is None or first.occurrence is None:
        return None
    middle = read_observation(source, right)
    if middle is None or middle.occurrence is None or middle.session != first.session:
        return None
    last = read_observation(source, left)
    # The middle sample was taken while the first screen was in this continuous occurrence.
    if last != first:
        return None
    return CommonVisibility(first, middle)
