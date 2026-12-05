import json
from dataclasses import asdict, dataclass

from app.display.accept import accept_confirmation
from app.display.device import read_device_state
from app.display.receipts import PresentationReceipt, get_receipt, save_receipt


@dataclass(frozen=True)
class Presentation:
    screen: str
    session: str
    revision: int
    picture: str
    artwork: str
    viewport: dict
    occurrence: int
    epoch: int


def present(program_db, device_db, screen, action):
    target = accept_confirmation(program_db, screen, action)
    with device_db:
        device_db.execute('BEGIN IMMEDIATE')
        try:
            return get_receipt(device_db, screen, action)
        except LookupError:
            pass
        state = read_device_state(device_db, screen)
        actual = Presentation(
            screen, target.session, target.revision, target.picture, target.artwork,
            target.viewport, state.sequence + 1, state.epoch,
        )
        receipt = PresentationReceipt(action, asdict(actual))
        save_receipt(device_db, receipt)
        device_db.execute(
            '''INSERT INTO devices(screen, epoch, readable, sequence, current_action)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(screen) DO UPDATE SET sequence = excluded.sequence,
                 current_action = excluded.current_action''',
            (screen, state.epoch, int(state.readable), actual.occurrence, action),
        )
        return receipt


def get_current_presentation(db, screen):
    row = db.execute(
        '''SELECT receipts.presentation
           FROM devices JOIN receipts
             ON devices.current_action = receipts.action AND devices.screen = receipts.screen
           WHERE devices.screen = ? AND devices.readable = 1''',
        (screen,),
    ).fetchone()
    if row is None:
        return None
    return Presentation(**json.loads(row['presentation']))
