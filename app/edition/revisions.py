import json
from dataclasses import dataclass


@dataclass(frozen=True)
class Draft:
    draft: str
    pages: list[dict]


@dataclass(frozen=True)
class PublishedRevision:
    revision: int
    draft: str
    pages: list[dict]

    def page(self, picture):
        for page in self.pages:
            if page['picture'] == picture:
                return page
        raise LookupError('unknown_picture')


def save_draft(db, draft, pages):
    if not isinstance(draft, str) or not draft.strip():
        raise ValueError('invalid_draft')
    if not isinstance(pages, list) or not pages:
        raise ValueError('invalid_pages')
    normalized = []
    seen = set()
    for page in pages:
        if not isinstance(page, dict):
            raise ValueError('invalid_page')
        picture = page.get('picture')
        artwork = page.get('artwork')
        screens = page.get('screens', {})
        if not isinstance(picture, str) or not picture.strip() or picture in seen:
            raise ValueError('invalid_or_repeated_picture')
        if artwork is not None and (not isinstance(artwork, str) or not artwork.strip()):
            raise ValueError('invalid_artwork')
        if not isinstance(screens, dict) or any(not screen.strip() for screen in screens):
            raise ValueError('invalid_screen_map')
        normalized.append({'picture': picture, 'artwork': artwork, 'screens': screens})
        seen.add(picture)
    with db:
        db.execute(
            '''INSERT INTO drafts(draft, pages) VALUES (?, ?)
               ON CONFLICT(draft) DO UPDATE SET pages = excluded.pages''',
            (draft, json.dumps(normalized)),
        )
    return Draft(draft, normalized)


def load_draft(db, draft):
    row = db.execute('SELECT pages FROM drafts WHERE draft = ?', (draft,)).fetchone()
    if row is None:
        raise LookupError('unknown_draft')
    return Draft(draft, json.loads(row['pages']))


def insert_revision(db, draft, pages):
    cursor = db.execute(
        'INSERT INTO revisions(draft, pages) VALUES (?, ?)', (draft, json.dumps(pages))
    )
    return PublishedRevision(cursor.lastrowid, draft, pages)


def get_revision(db, revision):
    row = db.execute(
        'SELECT draft, pages FROM revisions WHERE revision = ?', (revision,)
    ).fetchone()
    if row is None:
        raise LookupError('unknown_revision')
    return PublishedRevision(revision, row['draft'], json.loads(row['pages']))
