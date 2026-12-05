from dataclasses import dataclass

from app.edition.fit import validate_dimensions


@dataclass(frozen=True)
class Artwork:
    artwork: str
    size: tuple[int, int]
    data: bytes


def get_artwork(db, artwork):
    row = db.execute(
        'SELECT width, height, data FROM artworks WHERE artwork = ?', (artwork,)
    ).fetchone()
    if row is None:
        raise LookupError('unknown_artwork')
    return Artwork(artwork, (int(row['width']), int(row['height'])), row['data'])


def store_artwork(db, artwork, size, data):
    if not isinstance(artwork, str) or not artwork.strip():
        raise ValueError('invalid_artwork')
    width, height = validate_dimensions(size)
    if not isinstance(data, bytes) or not data:
        raise ValueError('missing_artwork_bytes')
    candidate = Artwork(artwork, (width, height), data)
    with db:
        db.execute('BEGIN IMMEDIATE')
        db.execute(
            '''INSERT INTO artworks(artwork, width, height, data) VALUES (?, ?, ?, ?)
               ON CONFLICT(artwork) DO NOTHING''',
            (artwork, str(width), str(height), data),
        )
        saved = get_artwork(db, artwork)
        if saved != candidate:
            raise FileExistsError('artwork_conflict')
        return saved
