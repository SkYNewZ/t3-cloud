from pathlib import Path

import pytest
from run import PROMPT, SSH_PASSWORD, Bench, Server


@pytest.mark.parametrize(
    ("line", "answer"),
    [
        ("[sudo] password for alice: ", "the password"),
        ("[sudo: authenticate] Password: ", "the password"),
        ("  Same password again: ", "the password"),
        ("  Apply them? [y/N] ", "y"),
        ("  GitHub: Enter to log in, s for later: ", "s"),
        ("  Key (empty for later): ", ""),
    ],
)
def test_answers(line: str, answer: str) -> None:
    server = Server(Bench(Path(), "test"), "debian:13")
    server.password = "the password"  # noqa: S105 (not a real one)
    assert PROMPT.search(line)
    assert not SSH_PASSWORD.search(line)
    assert server.answer(line) == answer


def test_password_asked_by_ssh_is_not_answered() -> None:
    assert SSH_PASSWORD.search("alice@192.0.2.1's password: ")
