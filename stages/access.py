import os
from io import StringIO

from pyinfra.operations import apt, files, server, systemd

from stages.common import ADMIN, CODENAME, DISTRO, HOME, is_true

# Sorts before the provider's files: their NOPASSWD still works until `lock`, for a run resumed from their account.
files.put(
    name="sudo asks for a password",
    src=StringIO("%sudo ALL=(ALL:ALL) ALL\n"),
    dest="/etc/sudoers.d/00-t3-cloud",
    mode="440",
)
server.user(  # noqa: S604 (the login shell of the account, not a command)
    name="Admin account",
    user=ADMIN,
    home=HOME,
    shell="/bin/bash",
    groups=["sudo"],
    append=True,
    create_home=True,
    public_keys=[os.environ["SSH_PUBLIC_KEY"]],
)

KEYRING = "/usr/share/keyrings/tailscale-archive-keyring.gpg"
REPO = f"https://pkgs.tailscale.com/stable/{DISTRO}"
files.download(name="Tailscale key", src=f"{REPO}/{CODENAME}.noarmor.gpg", dest=KEYRING, mode="644")
apt.sources_file(
    name="Tailscale repository",
    filename="tailscale",
    uris=REPO,
    suites=CODENAME,
    components="main",
    signed_by=KEYRING,
)
if not is_true("test -x /usr/sbin/tailscaled"):
    apt.update(name="Package lists with Tailscale", _retries=30, _retry_delay=10)
apt.packages(name="Tailscale", packages=["tailscale"], wait_for_lock=600)
systemd.service(name="Tailscale service", service="tailscaled", running=True, enabled=True)
