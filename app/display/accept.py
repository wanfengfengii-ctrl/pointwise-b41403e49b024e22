from app.program.dispatch import get_turn
from app.program.session import Conflict


def accept_confirmation(program_db, screen, action):
    turn = get_turn(program_db, action)
    if turn.target.screen != screen:
        raise Conflict('wrong_screen_for_action')
    if turn.state != 'dispatched':
        raise Conflict('action_not_dispatched')
    return turn.target
