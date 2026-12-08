"""Sessions the settings server grants after a password sign-in."""

from overmark.web.access import Sessions


def test_an_issued_token_is_valid_and_a_guess_is_not() -> None:
    sessions = Sessions()
    token = sessions.issue()
    assert sessions.valid(token)
    assert not sessions.valid(token + "x")
    assert not sessions.valid("")
    assert not sessions.valid(None)


def test_each_sign_in_gets_its_own_token() -> None:
    sessions = Sessions()
    assert sessions.issue() != sessions.issue()


def test_beyond_the_limit_the_oldest_session_ends() -> None:
    sessions = Sessions(limit=2)
    first, second, third = sessions.issue(), sessions.issue(), sessions.issue()
    assert not sessions.valid(first)
    assert sessions.valid(second)
    assert sessions.valid(third)
