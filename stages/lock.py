import os
from ipaddress import IPv4Address

from pyinfra.api import DeployError
from pyinfra.operations import files

from stages.common import ADMIN, FILES, ensure, is_true

RESCUE_IP = str(IPv4Address(os.environ["RESCUE_IP"]))
BACKUPS = "/var/backups/t3-cloud"


if not is_true(f"passwd -S {ADMIN} | grep -q '^{ADMIN} P '"):
    raise DeployError(
        f"{ADMIN} has no password: without it the console of the provider would be useless after this stage"
    )

# What the running sshd has read: a cut run loses `did_change`, and the clock of a new server can step back.
LOADED = "/var/lib/t3-cloud/sshd-loaded"
SUM = "cat /etc/ssh/sshd_config /etc/ssh/sshd_config.d/* | sha256sum"
SAME = f'[ "$(cat {LOADED})" = "$({SUM})" ]'
# Forgotten before the repair: a file edited by hand, then restored, would look like the one already loaded.
ensure(
    name="sshd: files changed since the last reload", state=f"{SAME} || ! test -e {LOADED}", commands=[f"rm {LOADED}"]
)
files.template(
    name="sshd: one account, keys only",
    src=str(FILES / "sshd.conf"),
    dest="/etc/ssh/sshd_config.d/00-t3-cloud.conf",
    mode="644",
    admin=ADMIN,
)
WANTED = "\n".join(
    (
        f"allowusers {ADMIN}",
        "authenticationmethods publickey",
        "kbdinteractiveauthentication no",
        "passwordauthentication no",
        "permitrootlogin no",
        "pubkeyauthentication yes",
    )
)
KEYS = "|".join(line.split()[0] for line in WANTED.splitlines())
# Read for each account that has a shell: a Match block can reopen what the general part closes.
ensure(
    name="sshd: no other file changes these values",
    state=f"""(
mkdir -p /run/sshd
for user in $(awk -F: '$7 ~ /sh$/ {{ print $1 }}' /etc/passwd); do
	got=$(sshd -T -C "user=$user,host={RESCUE_IP},addr={RESCUE_IP}" | grep -E '^({KEYS}) ' | LC_ALL=C sort)
	[ "$got" = '{WANTED}' ] || exit 1
done
)""",
    commands=[
        f"mkdir -p -m 700 {BACKUPS} && mkdir -p {BACKUPS}/sshd",
        "find /etc/ssh/sshd_config.d -mindepth 1 -maxdepth 1 ! -name 00-t3-cloud.conf "
        f"-exec mv --backup=numbered -t {BACKUPS}/sshd {{}} +",
        f"cp --backup=numbered /etc/ssh/sshd_config {BACKUPS}/sshd/ && "
        "cp /usr/share/openssh/sshd_config /etc/ssh/sshd_config",
    ],
)
ensure(
    name="sshd: reload",
    state=SAME,
    commands=[f"sshd -t && systemctl reload-or-try-restart ssh && {SUM} >{LOADED}"],
)

files.template(
    name="Firewall rules",
    src=str(FILES / "t3-firewall.nft"),
    dest="/etc/t3-firewall.nft",
    mode="600",
    rescue_ip=RESCUE_IP,
)
files.put(
    name="Firewall unit",
    src=str(FILES / "t3-firewall.service"),
    dest="/etc/systemd/system/t3-firewall.service",
    mode="644",
)
ensure(
    name="Reload the units",
    state="! systemctl show -p NeedDaemonReload --value t3-firewall.service | grep -q yes",
    commands=["systemctl daemon-reload"],
)
# Loads the file in an empty network namespace to know what the live table must look like, rule by rule.
LIST = "nft -s list table inet t3_cloud"
ensure(
    name="Load the firewall",
    state=f"""({LIST} && [ "$({LIST})" = "$(unshare -n sh -c 'nft -f /etc/t3-firewall.nft && {LIST}')" ])""",
    commands=["nft -f /etc/t3-firewall.nft"],
)

# The rule of the admin, written by `access`, is the only one that stays.
OWN = "--exclude=zz-t3-cloud"
OPEN = r"^[[:space:]]*(#[0-9]|[^#[:space:]]).*(NOPASSWD|!authenticate)"
ensure(
    name="sudo: no other rule without a password",
    state=f"! grep -rqE {OWN} '{OPEN}' /etc/sudoers /etc/sudoers.d",
    commands=[
        f"mkdir -p -m 700 {BACKUPS} && mkdir -p {BACKUPS}/sudoers",
        f"grep -rlE {OWN} '{OPEN}' /etc/sudoers.d | xargs -r -d '\\n' mv --backup=numbered -t {BACKUPS}/sudoers",
        f"if grep -qE '{OPEN}' /etc/sudoers; then cp --backup=numbered /etc/sudoers {BACKUPS}/sudoers/ && "
        "sed 's/NOPASSWD:/PASSWD:/g; s/!authenticate/authenticate/g' /etc/sudoers >/etc/sudoers.t3-cloud && "
        "visudo -cf /etc/sudoers.t3-cloud && chmod 440 /etc/sudoers.t3-cloud && "
        "mv /etc/sudoers.t3-cloud /etc/sudoers; fi",
    ],
)
