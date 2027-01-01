import os
from io import StringIO

from pyinfra.operations import apt, files, server, systemd

from stages.common import ADMIN, CODENAME, DISTRO, HOME, is_true

# No password: agents install what they miss, and the docker group already makes this account root.
files.put(
    name="sudo without a password for the admin",
    src=StringIO(f"{ADMIN} ALL=(ALL:ALL) NOPASSWD: ALL\n"),
    # sudo applies the last rule that matches: a provider's file must not come after this one.
    dest="/etc/sudoers.d/zz-t3-cloud",
    mode="440",
)
files.file(name="Former sudo rule", path="/etc/sudoers.d/00-t3-cloud", present=False)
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
apt.packages(name="Tailscale", packages=["tailscale"])
systemd.service(name="Tailscale service", service="tailscaled", running=True, enabled=True)
