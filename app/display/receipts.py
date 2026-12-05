import json
from dataclasses import dataclass


@dataclass(frozen=True)
class PresentationReceipt:
    action: str
    presentation: dict


def get_receipt(db, screen, action):
    row = db.execute(
        'SELECT presentation FROM receipts WHERE screen = ? AND action = ?', (screen, action)
    ).fetchone()
    if row is None:
        raise LookupError('unknown_receipt')
    return PresentationReceipt(action, json.loads(row['presentation']))


def save_receipt(db, receipt):
    presentation = receipt.presentation
    db.execute(
        'INSERT INTO receipts(action, screen, occurrence, presentation) VALUES (?, ?, ?, ?)',
        (receipt.action, presentation['screen'], presentation['occurrence'], json.dumps(presentation)),
    )
