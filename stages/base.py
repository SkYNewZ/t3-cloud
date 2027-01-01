import os
from io import StringIO

from pyinfra.facts.apt import noninteractive_apt
from pyinfra.operations import apt, files, server, systemd

from stages.common import FILES, ensure, is_true

NAME = os.environ["SERVER_NAME"]
CONTAINER = is_true("systemd-detect-virt --container")

files.put(
    name="Automatic updates",
    src=str(FILES / "apt.conf"),
    dest="/etc/apt/apt.conf.d/52t3-cloud",
    mode="644",
)
# apt does not wait for the lock of the lists, which a new server holds during its first minutes.
apt.update(name="Package lists", cache_time=2 * 86400, _retries=30, _retry_delay=10)
ensure(
    name="System updates",
    state="! apt-get -s dist-upgrade | grep -q ^Inst",
    commands=[noninteractive_apt("dist-upgrade")],
)
apt.packages(
    name="Base packages",
    packages=[
        "sudo",
        "nftables",
        "locales",
        "tzdata",
        "unattended-upgrades",
        "curl",
        "wget",
        "ca-certificates",
        "gpg",
        "git",
        "gcc",
        "libc6-dev",
        "build-essential",
        "pkg-config",
        "unzip",
        "zip",
        "jq",
        "rsync",
        "openssh-client",
        "openssh-server",
        "tmux",
        "btop",
        "lsof",
        "restic",
        "ripgrep",
        "fd-find",
        "smartmontools",
        "dbus-user-session",
        "systemd-timesyncd",
        # Shared libraries a downloaded headless Chromium needs.
        "libnss3",
        "libnspr4",
        "libasound2t64",
        "libatk1.0-0t64",
        "libatk-bridge2.0-0t64",
        "libatspi2.0-0t64",
        "libcairo2",
        "libcups2t64",
        "libdbus-1-3",
        "libdrm2",
        "libgbm1",
        "libglib2.0-0t64",
        "libpango-1.0-0",
        "libx11-6",
        "libxcb1",
        "libxcomposite1",
        "libxdamage1",
        "libxext6",
        "libxfixes3",
        "libxkbcommon0",
        "libxrandr2",
    ],
)
files.link(name="fd command", path="/usr/local/bin/fd", target="/usr/bin/fdfind")

files.put(
    name="Keep the name across reboots",
    src=StringIO("preserve_hostname: true\nmanage_etc_hosts: false\n"),
    dest="/etc/cloud/cloud.cfg.d/99-t3-cloud.cfg",
    mode="644",
)
server.hostname(name="Server name", hostname=NAME)
# Written in place: /etc/hosts is a mount in a container, and a rename over it fails.
ensure(
    name="Server name in /etc/hosts",
    state=f"grep -qE '^127\\.0\\.1\\.1[[:space:]]+{NAME}$' /etc/hosts",
    commands=[
        "hosts=$(sed '/^127\\.0\\.1\\.1[[:space:]]/d' /etc/hosts) && "
        f"printf '%s\\n127.0.1.1 {NAME}\\n' \"$hosts\" >/etc/hosts"
    ],
)
# Not timedatectl: its first call in a container shifts the clock of the machine that hosts it.
files.link(name="Timezone", path="/etc/localtime", target="/usr/share/zoneinfo/Europe/Paris")
files.put(name="Timezone name", src=StringIO("Europe/Paris\n"), dest="/etc/timezone", mode="644")
ensure(
    name="Locale",
    state="locale -a | grep -qi '^en_US.utf-\\?8$' && grep -qx 'LANG=\"\\?en_US.UTF-8\"\\?' /etc/default/locale",
    commands=[
        "sed -i 's/^# *\\(en_US.UTF-8 UTF-8\\)/\\1/' /etc/locale.gen",
        "locale-gen",
        "update-locale LANG=en_US.UTF-8",
    ],
)
# A Mac terminal sends LC_CTYPE=UTF-8, a name Linux lacks. A profile script would run after bash has already complained.
files.link(name="Locale name sent by a Mac", path="/usr/lib/locale/UTF-8", target="C.utf8")

if not CONTAINER:
    systemd.service(name="Time synchronisation", service="systemd-timesyncd", running=True, enabled=True)
    # swapon comes last: it is the state read here, so a run cut before it starts over.
    ensure(
        name="Swap file",
        state="swapon --show --noheadings | grep -q . || findmnt -no FSTYPE / | grep -qE '^(btrfs|zfs)$'",
        commands=[
            "gb=$(awk '/^MemTotal/ { g = int($2/2097152 + 0.5); print (g < 4 ? 4 : (g > 16 ? 16 : g)) }' /proc/meminfo)"
            # A quarter of the free space at most: Docker and the agents need the rest.
            " && max=$(($(df --output=avail -BG / | tail -n 1 | tr -dc 0-9) / 4)) && gb=$((gb < max ? gb : max))"
            " && rm -f /swapfile && fallocate -l ${gb}G /swapfile && chmod 600 /swapfile && mkswap /swapfile",
            "grep -q '^/swapfile ' /etc/fstab || echo '/swapfile none swap sw 0 0' >>/etc/fstab",
            "swapon /swapfile",
        ],
    )
    files.put(
        name="Kernel settings",
        src=StringIO("vm.swappiness = 10\nfs.inotify.max_user_instances = 1024\n"),
        dest="/etc/sysctl.d/60-t3-cloud.conf",
        mode="644",
    )
    server.sysctl(name="Swappiness", key="vm.swappiness", value=10)
    # Every development server and agent takes several, and the default is 128 for the whole account.
    server.sysctl(name="File watchers", key="fs.inotify.max_user_instances", value=1024)

# Debian 13 and Ubuntu 26.04 keep /tmp in memory, which the agents need. Masked, it is on the disk from the next boot.
# Not when /etc/fstab mounts it: the mask would win over that line, and a boot that misses a mount can stop there.
if not is_true("findmnt --fstab /tmp"):
    files.link(name="Temporary files on the disk", path="/etc/systemd/system/tmp.mount", target="/dev/null", force=True)

files.put(
    name="Journal size",
    src=StringIO("[Journal]\nSystemMaxUse=1G\n"),
    dest="/etc/systemd/journald.conf.d/t3-cloud.conf",
    mode="644",
)
ensure(
    name="Restart the journal",
    state="""[ "$(stat -c %Z /etc/systemd/journald.conf.d/t3-cloud.conf)" -le \
"$(systemctl show --timestamp=unix -p ExecMainStartTimestamp --value systemd-journald | tr -d @)" ]""",
    commands=["systemctl restart systemd-journald"],
)

files.put(name="Reboot script", src=str(FILES / "t3-reboot.sh"), dest="/usr/local/sbin/t3-reboot", mode="755")
for unit in ("t3-reboot.service", "t3-reboot.timer"):
    files.put(name=f"Unit {unit}", src=str(FILES / unit), dest=f"/etc/systemd/system/{unit}", mode="644")
ensure(
    name="Reload the units",
    state="! systemctl show -p NeedDaemonReload --value t3-reboot.service t3-reboot.timer | grep -q yes",
    commands=["systemctl daemon-reload"],
)
systemd.service(name="Nightly reboot check", service="t3-reboot.timer", running=True, enabled=True)

files.put(name="Greeting", src=str(FILES / "motd.sh"), dest="/etc/update-motd.d/00-t3-cloud", mode="755")
files.file(name="Debian's static greeting", path="/etc/motd", present=False)
OTHERS = "find -L /etc/update-motd.d -type f ! -name 00-t3-cloud -perm /111"
ensure(name="Other greetings off", state=f"! {OTHERS} | grep -q .", commands=[f"{OTHERS} -exec chmod a-x {{}} +"])
ensure(
    name="Ubuntu's news off",
    state="! systemctl is-enabled motd-news.timer",
    commands=[
        "systemctl disable --now motd-news.timer",
        "if [ -f /etc/default/motd-news ]; then sed -i 's/^ENABLED=.*/ENABLED=0/' /etc/default/motd-news; fi",
    ],
)
