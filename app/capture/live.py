from app.archive.artifact import Artifact, store_artifact
from app.archive.catalog import record_signature
from app.archive.provenance import freeze_origin
from app.archive.retrieve import retrieve
from app.display.observation import read_screen_state
from app.program.dispatch import get_turn
from app.program.session import Conflict, get_session, identifier

DISPLAYED = 'displayed'
WAITING = 'waiting'
RETIRED = 'retired'


def _retired(state, action):
    return action is not None and action in state.confirmed and state.current_action != action


def _probe(source, action, target):
    state = read_screen_state(source, target.screen)
    if not state.reachable:
        return WAITING, None
    sample = state.sample
    if sample is not None and state.current_action == action and (
        (sample.session, sample.picture, sample.revision)
        == (target.session, target.picture, target.revision)
    ):
        return DISPLAYED, sample
    # The action already had a confirmed occurrence on this screen and is no
    # longer the screen's current action: that occurrence has left the screen.
    # While the screen is merely unreadable, its current action is retained.
    if _retired(state, action):
        return RETIRED, None
    return WAITING, sample


def _evidence(source, left_action, right_action, left_target, right_target):
    """Collect a simultaneous live display of both designated actions.

    Alternating reads of the two screens prove that both designated
    occurrences stayed current across the whole window, not just in two
    adjacent samples.  Returns ``None`` when the live evidence cannot
    currently be verified, and raises ``Conflict`` when a designated
    occurrence is known to have left the screen.
    """
    pairs = []
    for action, target in (
        (left_action, left_target), (right_action, right_target),
        (left_action, left_target), (right_action, right_target),
        (left_action, left_target),
    ):
        verdict, sample = _probe(source, action, target)
        if verdict == RETIRED:
            raise Conflict('designated_occurrence_retired')
        pairs.append((verdict, sample))
    if all(verdict == DISPLAYED for verdict, _ in pairs):
        left_samples = [sample for verdict, sample in (pairs[0], pairs[2], pairs[4])]
        right_samples = [sample for verdict, sample in (pairs[1], pairs[3])]
        stable = all(sample == left_samples[0] for sample in left_samples)
        stable = stable and all(sample == right_samples[0] for sample in right_samples)
        if stable:
            return pairs[4][1], pairs[3][1]
    return None


def _issued(db, number):
    return {
        'capture': number,
        'state': 'issued',
        'artifact': retrieve(db, 'signature:' + number, with_originals=False).artifact,
    }


def _pending(number):
    return {'capture': number, 'state': 'pending', 'artifact': None}


def _row(db, number):
    return db.execute(
        '''SELECT left_screen, right_screen, kind, session, left_action, right_action, artifact
           FROM captures WHERE capture = ?''',
        (number,),
    ).fetchone()


def _matches(row, session, screens, left_action, right_action):
    return (
        row['kind'] == 'live' and row['session'] == session
        and row['left_action'] == left_action and row['right_action'] == right_action
        and (row['left_screen'], row['right_screen']) == tuple(screens)
    )


def _bind(db, number, session, screens, left_action, right_action):
    row = _row(db, number)
    if row is not None:
        if not _matches(row, session, screens, left_action, right_action):
            raise Conflict('capture_conflict')
        return row
    if get_session(db, session).state != 'open':
        raise Conflict('session_not_open')
    db.execute(
        '''INSERT INTO captures(
               capture, left_screen, right_screen, kind, session, left_action, right_action
           ) VALUES (?, ?, ?, 'live', ?, ?, ?)''',
        (number, screens[0], screens[1], session, left_action, right_action),
    )
    return _row(db, number)


def live_capture(db, source, number, session, left_action, right_action):
    for value in (number, session, left_action, right_action):
        identifier(value)
    row = _row(db, number)
    if row is not None:
        if row['kind'] != 'live' or (
            row['session'], row['left_action'], row['right_action'],
        ) != (session, left_action, right_action):
            raise Conflict('capture_conflict')
        if row['artifact'] is not None:
            return _issued(db, number)
    show = get_session(db, session)
    screens = [entry['screen'] for entry in show.screens]
    left_turn = get_turn(db, left_action)
    right_turn = get_turn(db, right_action)
    if left_turn.target.session != session or right_turn.target.session != session:
        raise Conflict('action_session_conflict')
    if left_turn.target.screen != screens[0] or right_turn.target.screen != screens[1]:
        raise Conflict('action_screen_conflict')
    if row is not None and (row['left_screen'], row['right_screen']) != tuple(screens):
        raise Conflict('capture_conflict')
    if show.state != 'open':
        raise Conflict('session_not_open')
    evidence = _evidence(source, left_action, right_action, left_turn.target, right_turn.target)
    with db:
        db.execute('BEGIN IMMEDIATE')
        row = _bind(db, number, session, screens, left_action, right_action)
        if row['artifact'] is not None:
            return _issued(db, number)
        if evidence is None:
            return _pending(number)
        left, right = evidence
        origins = [
            freeze_origin(db, left, left_action),
            freeze_origin(db, right, right_action),
        ]
        artifact = Artifact('signature:' + number, number, session, origins)
        store_artifact(db, artifact)
        record_signature(db, artifact)
        db.execute(
            'UPDATE captures SET artifact = ? WHERE capture = ? AND artifact IS NULL',
            (artifact.number, number),
        )
    return _issued(db, number)
