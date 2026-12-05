from dataclasses import dataclass


@dataclass(frozen=True)
class Viewport:
    x: int
    y: int
    width: int
    height: int


def validate_dimensions(size):
    if not isinstance(size, (tuple, list)) or len(size) != 2:
        raise ValueError('invalid_dimensions')
    width, height = size
    if type(width) is not int or type(height) is not int or min(width, height) <= 0:
        raise ValueError('invalid_dimensions')
    return width, height


def fit_viewport(source, target):
    width, height = validate_dimensions(source)
    screen_width, screen_height = validate_dimensions(target)
    if screen_width * height <= screen_height * width:
        fitted_width = screen_width
        fitted_height = max(1, height * screen_width // width)
    else:
        fitted_width = max(1, width * screen_height // height)
        fitted_height = screen_height
    return Viewport(
        (screen_width - fitted_width) // 2,
        (screen_height - fitted_height) // 2,
        fitted_width,
        fitted_height,
    )
