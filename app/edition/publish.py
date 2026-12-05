from dataclasses import dataclass

from app.edition.proof import ProofReport, review_draft
from app.edition.revisions import insert_revision


@dataclass(frozen=True)
class PublishResult:
    revision: int | None
    proof: ProofReport


def publish(db, draft):
    with db:
        db.execute('BEGIN IMMEDIATE')
        proof = review_draft(db, draft)
        if not proof.accepted:
            return PublishResult(None, proof)
        revision = insert_revision(db, draft, proof.pages)
        return PublishResult(revision.revision, proof)
