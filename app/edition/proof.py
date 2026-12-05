from dataclasses import asdict, dataclass

from app.edition.artwork import get_artwork
from app.edition.fit import fit_viewport, validate_dimensions
from app.edition.revisions import load_draft


@dataclass(frozen=True)
class ProofReport:
    draft: str
    accepted: bool
    pages: list[dict]
    previews: list[dict]
    errors: list[dict]


def review_draft(db, draft):
    stored = load_draft(db, draft)
    pages = []
    previews = []
    errors = []
    for page in stored.pages:
        picture = page['picture']
        try:
            artwork = get_artwork(db, page['artwork'])
        except LookupError:
            artwork = None
            errors.append({'picture': picture, 'error': 'missing_artwork'})
        screens = {}
        if not page['screens']:
            errors.append({'picture': picture, 'error': 'missing_screen_size'})
        for screen, size in page['screens'].items():
            try:
                screens[screen] = list(validate_dimensions(size))
            except ValueError:
                errors.append({'picture': picture, 'screen': screen, 'error': 'invalid_dimensions'})
                continue
            if artwork is not None:
                previews.append({
                    'picture': picture,
                    'screen': screen,
                    'viewport': asdict(fit_viewport(artwork.size, screens[screen])),
                })
        if artwork is not None:
            pages.append({
                'picture': picture,
                'artwork': artwork.artwork,
                'source_size': list(artwork.size),
                'screens': screens,
            })
    return ProofReport(draft, not errors, pages, previews, errors)
