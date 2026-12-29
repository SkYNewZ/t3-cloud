"""Settings from .env (exported by `install`) and the helpers every stage shares."""

import os
from pathlib import Path

from pyinfra import host
from pyinfra.api import operation
from pyinfra.facts.server import Arch, Command, LinuxDistribution

ROOT = Path(__file__).resolve().parent.parent
FILES = ROOT / "files"

ADMIN = os.environ["ADMIN_USER"]
HOME = f"/home/{ADMIN}"

_release = host.get_fact(LinuxDistribution)["release_meta"]
DISTRO = _release["ID"]
CODENAME = _release["VERSION_CODENAME"]
ARCH = {"x86_64": "amd64", "aarch64": "arm64"}[host.get_fact(Arch)]


def is_true(command: str) -> bool:
    """Whether a shell condition holds now. Inside `_if=lambda: ...` it is read when the operation runs."""
    return host.get_fact(Command, f"if ( {command} ) >/dev/null 2>&1; then echo yes; else echo no; fi") == "yes"


@operation()
def ensure(state: str, commands: list[str]):
    """Unlike `_if`, the state is also read for the list of proposed changes, which then stays empty."""
    if not is_true(state):
        yield from commands
