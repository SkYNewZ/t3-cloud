"""Agents, Git identity and agent configuration, in the admin account."""

import os

from pyinfra.operations import files, git, server

from stages.common import ADMIN, HOME, is_true

GIT_EMAIL = os.environ["GIT_EMAIL"]
SERVER_NAME = os.environ["SERVER_NAME"]
HARNESS = f"{HOME}/src/claude-code-setup"
KEY = f"{HOME}/.ssh/id_ed25519"
SIGNERS = f"{HOME}/.config/git/allowed_signers"
NODE = f"{HOME}/.local/share/mise/installs/node/lts/bin"
USER_SYSTEMCTL = f"systemctl --user --machine={ADMIN}@.host"


def as_admin(name: str, command: str) -> None:
    server.shell(
        name=name,
        commands=[f"set -o pipefail; export XDG_RUNTIME_DIR=/run/user/$(id -u); {command}"],
        _su_user=ADMIN,
        _use_su_login=True,
        _shell_executable="bash",
    )


# Conditions below are plain `if`: no earlier operation of this stage changes what they read.
if not is_true(f"test -e /var/lib/systemd/linger/{ADMIN} && {USER_SYSTEMCTL} is-active default.target"):
    server.shell(
        name="User services without an open session",
        commands=[f"loginctl enable-linger {ADMIN}", f"systemctl start user@$(id -u {ADMIN}).service"],
    )

for command, installer in (
    ("claude", "curl -fsSL https://claude.ai/install.sh | bash -s stable"),
    ("codex", "curl -fsSL https://chatgpt.com/codex/install.sh | CODEX_NON_INTERACTIVE=1 sh"),
    ("agy", "curl -fsSL https://antigravity.google/cli/install.sh | bash"),
):
    if not is_true(f"test -x {HOME}/.local/bin/{command}"):
        as_admin(f"{command} installed", installer)
    files.link(
        name=f"{command} for every shell", path=f"/usr/local/bin/{command}", target=f"{HOME}/.local/bin/{command}"
    )

if not is_true(f"test -x {NODE}/node"):
    as_admin("Node LTS", "mise use --global node@lts")
for command in ("node", "npx"):
    files.link(name=f"{command} for every shell", path=f"/usr/local/bin/{command}", target=f"{NODE}/{command}")

if not is_true(f"test -e {KEY}"):
    as_admin("SSH key", f"install -d -m 700 ~/.ssh && ssh-keygen -q -t ed25519 -N '' -C {SERVER_NAME} -f {KEY}")
if not is_true(f"test -s {KEY}.pub"):
    as_admin("Public half of the SSH key", f"[ -s {KEY}.pub ] || ssh-keygen -y -f {KEY} >{KEY}.pub")
signer = f"{GIT_EMAIL} $(cut -d ' ' -f 1,2 {KEY}.pub)"
if not is_true(f'grep -qxF "{signer}" {SIGNERS}'):
    as_admin(
        "Key trusted for signatures",
        f'mkdir -p ~/.config/git; grep -qxF "{signer}" {SIGNERS} || echo "{signer}" >>{SIGNERS}',
    )

for key, value in {
    "user.name": os.environ["GIT_NAME"],
    "user.email": GIT_EMAIL,
    "user.signingkey": f"{KEY}.pub",
    "gpg.format": "ssh",
    "gpg.ssh.allowedSignersFile": SIGNERS,
    "commit.gpgsign": "true",
    "tag.gpgsign": "true",
    "init.defaultBranch": "main",
}.items():
    git.config(name=f"Git {key}", key=key, value=value, _su_user=ADMIN, _use_su_login=True)

if not is_true(f"test -e {HOME}/.config/ponytail/config.json"):
    as_admin(
        "Ponytail level",
        """mkdir -p ~/.config/ponytail && echo '{"defaultMode":"full"}' >~/.config/ponytail/config.json""",
    )

# setup.sh skips an agent whose folder does not exist, and Skills Manager looks for antigravity-cli.
for folder in (".codex", ".gemini/antigravity-cli"):
    files.directory(name=f"~/{folder}", path=f"{HOME}/{folder}", _su_user=ADMIN, _use_su_login=True)
git.repo(
    name="Agent configuration repository",
    src=os.environ["HARNESS_REPO"],
    dest=HARNESS,
    pull=False,
    _su_user=ADMIN,
    _use_su_login=True,
)
if not is_true(f"test -s {HOME}/.local/state/claude-code-setup/applied"):
    as_admin("Agent configuration applied", f"{HARNESS}/pull.sh")
if not is_true(
    f"{USER_SYSTEMCTL} is-enabled claude-code-setup.timer && {USER_SYSTEMCTL} is-active claude-code-setup.timer"
):
    # The service is linked but not started: it fails until `skills` has restored the library.
    as_admin(
        "Daily update of the agent configuration",
        f"systemctl --user enable {HARNESS}/systemd/claude-code-setup.service"
        f" && systemctl --user enable --now {HARNESS}/systemd/claude-code-setup.timer",
    )
