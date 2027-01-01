"""Runs the real ./t3-cloud against throwaway systemd containers. Usage: run.py debian:13 ubuntu:24.04"""

import os
import pty
import re
import secrets
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
ADMIN = "alice"
SSHD = "/etc/ssh/sshd_config.d/00-t3-cloud.conf"
DECOY = "t3c-decoy"
CUT_AT = "Docker, GitHub CLI and mise"
HAND_EDIT = "# edited by hand"
# The upload, what Codex writes at each start, and the daily timer, which first runs two minutes after a boot.
OWN_LIFE = re.compile(rf"^/home/{ADMIN}/\.t3-cloud/|/\.codex/tmp/|skills-manager/|/timers/stamp-|/FETCH_HEAD$")
RUN_TIMEOUT = 1200

ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\r")
PROMPT = re.compile(r"[:?\])>…]\s*$")
SSH_PASSWORD = re.compile(r"@\S+'s password:")
PASSWORD = re.compile(r"password", re.I)
APPLY = re.compile(r"y/n", re.I)
LATER = re.compile(r"\bs\b.*later", re.I)

# Reads its needles on stdin, so that they never are in the arguments it looks through.
WATCHER = r"""
mapfile -t needles
echo ready
while :; do
	for p in /proc/[0-9]*; do
		mapfile -d '' -t words 2>/dev/null <"$p/cmdline"
		mapfile -d '' -t vars 2>/dev/null <"$p/environ"
		for i in "${!needles[@]}"; do
			[[ "${words[*]} ${vars[*]}" == *"${needles[i]}"* ]] && echo "needle $i ${words[0]}"
		done
	done
	sleep 0.1
done 2>/dev/null
"""


class Stop(Exception):
    """The next cases mean nothing after this failure."""


def docker(*args: str, stdin: str | None = None, check: bool = True, timeout: int = 300) -> str:
    done = subprocess.run(["docker", *args], input=stdin, capture_output=True, text=True, timeout=timeout)
    if check and done.returncode:
        raise RuntimeError(f"docker {' '.join(args)[:200]}: {done.stderr.strip()}")
    return done.stdout.strip()


def wait_until(condition, seconds: int) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(1)
    return False


@dataclass
class Bench:
    """What the distributions share: keys, agent, ssh wrapper, and the container that plays the Internet."""

    root: Path
    prefix: str
    environ: dict[str, str] = field(default_factory=dict)
    running: set[subprocess.Popen] = field(default_factory=set)
    closed: bool = False

    @property
    def client(self) -> str:
        return f"{self.prefix}-client"

    @property
    def socket(self) -> Path:
        return self.root / "agent"

    @property
    def crowded(self) -> Path:
        """Like 1Password's: a space in the path, and more keys than the six sshd accepts to try."""
        return self.root / "crowded agent"

    def prepare(self) -> list[subprocess.Popen]:
        others = [f"other{i}" for i in range(7)]
        for key in ("good", "wrong", *others):
            subprocess.run(["ssh-keygen", "-qN", "", "-t", "ed25519", "-C", key, "-f", self.root / key], check=True)
        agents = []
        for socket, keys in ((self.socket, ["good"]), (self.crowded, [*others, "good"])):
            agents.append(subprocess.Popen(["ssh-agent", "-D", "-a", socket], stdout=subprocess.DEVNULL))
            wait_until(socket.exists, 10)
            environ = {**os.environ, "SSH_AUTH_SOCK": str(socket)}
            subprocess.run(["ssh-add", "-q", *(self.root / key for key in keys)], env=environ, check=True)
        self.environ = {**os.environ, "SSH_AUTH_SOCK": str(self.socket)}

        # ssh finds ~/.ssh through the account, not $HOME: only options keep it away from the owner's files.
        options = f"-F /dev/null -o UserKnownHostsFile='{self.root}/known_hosts' -o IdentityFile=none"
        binaries = self.root / "bin"
        binaries.mkdir()
        wrapper = binaries / "ssh"
        wrapper.write_text(f'#!/bin/sh\nexec {shutil.which("ssh")} {options} "$@"\n')
        wrapper.chmod(0o755)
        self.environ["PATH"] = f"{binaries}:{os.environ['PATH']}"
        docker("run", "-d", "--init", "--name", self.client, "alpine:3.23", "sleep", "infinity")
        return agents

    def reaches(self, address: str, port: int) -> bool:
        command = ["docker", "exec", self.client, "nc", "-z", "-w", "3", address, str(port)]
        return subprocess.run(command, capture_output=True, timeout=30).returncode == 0

    def clean_up(self) -> None:
        self.closed = True
        for listing, remove in (
            (("ps", "-aq", "--filter", f"name=^{self.prefix}"), ("rm", "-fv")),
            (("network", "ls", "-q", "--filter", f"name=^{self.prefix}"), ("network", "rm")),
            (("images", "-q", self.prefix), ("rmi", "-f")),
        ):
            found = docker(*listing, check=False).split()
            if found:
                docker(*remove, *dict.fromkeys(found), check=False)
        for process in list(self.running):
            with suppress(OSError):
                os.killpg(process.pid, signal.SIGKILL)


@dataclass
class Run:
    code: int
    text: str
    asked: list[str]


def problems(run: Run) -> str:
    return " | ".join(line.strip() for line in run.text.splitlines() if "✗" in line) or run.text.strip()[-300:]


class Server:
    def __init__(self, bench: Bench, distro: str) -> None:
        self.bench = bench
        self.distro = distro
        self.slug = distro.replace(":", "-")
        self.name = f"{bench.prefix}-{self.slug}"
        self.dir = bench.root / self.slug
        self.password = secrets.token_hex(12)
        self.results: dict[str, tuple[bool, str]] = {}
        self.rescue_ip = self.ip = self.ip6 = ""

    def check(self, name: str, passed: bool, detail: str = "") -> bool:
        self.results[name] = (passed, detail)
        print(f"[{self.distro}] {'✓' if passed else '✗'} {name}{'' if passed else f': {detail}'}", flush=True)
        return passed

    def sh(self, script: str, stdin: str | None = None, check: bool = True) -> str:
        return docker("exec", "-i", self.name, "bash", "-c", script, stdin=stdin, check=check)

    def ssh(self, user: str, *command: str, options: tuple[str, ...] = ()) -> subprocess.CompletedProcess[str]:
        batch = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=5", "-o", "StrictHostKeyChecking=accept-new"]
        return subprocess.run(
            [self.bench.root / "bin/ssh", *batch, *options, f"{user}@{self.ip}", *command],
            env=self.bench.environ,
            capture_output=True,
            text=True,
            timeout=60,
        )

    def logs_in(self, user: str) -> bool:
        return self.ssh(user, "true").returncode == 0

    def methods(self) -> str:
        refusal = self.ssh("root", "true", options=("-o", "PreferredAuthentications=none")).stderr
        found = re.search(r"Permission denied \((.*?)\)", refusal)
        return found[1] if found else refusal.strip()

    def booted(self) -> None:
        # Docker mounts these two, which forbids the atomic replacement any installer does on a real server.
        self.sh("umount /etc/hostname /etc/hosts 2>/dev/null; true")
        wait_until(lambda: self.sh("systemctl is-system-running", check=False) in ("running", "degraded"), 60)

    def start(self) -> None:
        self.dir.mkdir()
        image = f"{self.bench.prefix}:{self.slug}"
        docker("build", "-q", "--build-arg", f"BASE={self.distro}", "-t", image, str(HERE), timeout=600)
        docker("network", "create", "--ipv6", self.name)
        docker("network", "connect", self.name, self.bench.client)
        options = [
            "--privileged",
            "--cgroupns=private",
            "--tmpfs=/run",
            "--tmpfs=/run/lock",
            "--volume=/var/lib/docker",
            "--volume=/var/lib/containerd",
        ]
        docker("run", "-d", "--name", self.name, "--network", self.name, "--hostname", "fresh", *options, image)
        self.booted()
        self.sh("printf 'fresh\\n' >/etc/hostname; printf '127.0.0.1 localhost\\n127.0.1.1 fresh\\n' >/etc/hosts")
        self.sh(
            "install -d -m 700 /root/.ssh; cat >/root/.ssh/authorized_keys", (self.bench.root / "good.pub").read_text()
        )
        template = "{{range .NetworkSettings.Networks}}{{.IPAddress}} {{.GlobalIPv6Address}}{{end}}"
        self.ip, self.ip6 = docker("inspect", "-f", template, self.name).split()
        wait_until(lambda: self.logs_in("root"), 30)
        self.rescue_ip = self.ssh("root", "echo $SSH_CONNECTION").stdout.split()[0]

    def settings(self, key: str) -> Path:
        path = self.dir / f"{key}.env"
        values = {
            "SERVER_ADDRESS": self.ip,
            "SERVER_NAME": "t3-test",
            "ADMIN_USER": ADMIN,
            "RESCUE_IP": self.rescue_ip,
            "SSH_PUBLIC_KEY": (self.bench.root / f"{key}.pub").read_text().strip(),
            "SSH_IDENTITY_AGENT": self.bench.crowded if key == "good" else self.bench.socket,
            "GIT_NAME": "Alice Example",
            "GIT_EMAIL": "alice@example.com",
            "TAILSCALE_TAG": "tag:t3",
            "TAILNET": "example.invalid",
            "FORGE_HOST": "",
            "HARNESS_REPO": "https://github.com/SkYNewZ/claude-code-setup.git",
            "SKILLS_REPO": "https://github.com/alice/skills.git",
        }
        path.write_text("".join(f'{name}="{value}"\n' for name, value in values.items()))
        return path

    def answer(self, line: str) -> str:
        if PASSWORD.search(line):
            return self.password
        if APPLY.search(line):
            return "y"
        return "s" if LATER.search(line) else ""

    def install(self, label: str, key: str = "good", cut_at: str | None = None) -> Run:
        """Runs ./t3-cloud in a terminal and answers it. With cut_at, kills it soon after that text appears."""
        if self.bench.closed:
            raise Stop
        master, slave = pty.openpty()
        environ = {**self.bench.environ, "T3_CLOUD_ENV": str(self.settings(key)), "TERM": "xterm-256color"}
        process = subprocess.Popen(
            [REPO / "t3-cloud"], stdin=slave, stdout=slave, stderr=slave, env=environ, cwd=REPO, start_new_session=True
        )
        self.bench.running.add(process)
        os.close(slave)
        raw, asked, answered_at = b"", [], 0
        end = time.monotonic() + RUN_TIMEOUT
        with (self.dir / f"{label}.log").open("wb") as log:
            while time.monotonic() < end:
                if select.select([master], [], [], 1.5)[0]:
                    try:
                        chunk = os.read(master, 65536)
                    except OSError:  # Linux: the terminal closed.
                        break
                    if not chunk:
                        break
                    raw += chunk
                    log.write(chunk)
                    log.flush()
                    if cut_at and cut_at in ANSI.sub("", raw.decode(errors="replace")):
                        time.sleep(4)  # apt is then at work.
                        break
                    continue
                if process.poll() is not None:
                    break
                line = ANSI.sub("", raw[answered_at:].decode(errors="replace")).rsplit("\n", 1)[-1]
                if SSH_PASSWORD.search(line):
                    raw += b"\n[stopped: the only key is in the agent, ssh must not ask for a password]"
                    break
                if PROMPT.search(line):
                    asked.append(line.strip())
                    answered_at = len(raw)
                    os.write(master, self.answer(line).encode() + b"\n")
        cut = process.poll() is None
        # Before the wait: on macOS a killed process stays until its terminal is drained or closed.
        if cut_at and cut:
            os.killpg(process.pid, signal.SIGHUP)  # What closing the window does.
        os.close(master)
        try:
            process.wait(5)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()
        self.bench.running.discard(process)
        text = ANSI.sub("", raw.decode(errors="replace"))
        if cut and not cut_at and process.returncode < 0:
            text += f"\n[no end after {RUN_TIMEOUT} s]"
        return Run(process.returncode, text, asked)

    def snapshot(self) -> dict[str, str]:
        script = r"""
            find /etc /usr/local /opt /root /home /var/backups/t3-cloud -xdev \
                \( -type f -o -type l \) -printf '%p\t%s %T@ %m %u %l\n'
            systemctl show ssh docker tailscaled nftables -p Id -p ActiveEnterTimestampMonotonic --value | paste - - -
        """
        lines = self.sh(script, check=False).splitlines()
        entries = dict(line.partition("\t")[::2] for line in lines if line)
        return {name: state for name, state in entries.items() if not OWN_LIFE.search(name)}

    def exposure(self, moment: str) -> None:
        """What the Internet and the owner see."""
        ports = [(a, p) for a in (self.ip, self.ip6) for p in (22, 8080)]
        reached = [f"{a} {p}" for a, p in ports if self.bench.reaches(a, p)]
        self.check(f"Internet refused on 22 and 8080, IPv4 and IPv6 ({moment})", not reached, f"open: {reached}")
        self.check(f"RESCUE_IP gets in as {ADMIN} ({moment})", self.logs_in(ADMIN), "refused")
        methods, root = self.methods(), self.logs_in("root")
        self.check(
            f"root and passwords refused ({moment})",
            not root and methods == "publickey",
            f"root gets in: {root}, methods: {methods}",
        )

    def slow_upgrade(self) -> None:
        """Leaves another apt at work, with a package half configured, like the automatic upgrades."""
        self.sh(r"""
            mkdir -p /root/slow/DEBIAN
            printf '%s\n' 'Package: slow' 'Version: 1' 'Architecture: all' 'Maintainer: a' 'Description: a' \
                >/root/slow/DEBIAN/control
            printf '#!/bin/sh\nsleep 40\n' >/root/slow/DEBIAN/postinst
            chmod 755 /root/slow/DEBIAN/postinst
            dpkg-deb -b /root/slow /root/slow.deb
        """)
        docker("exec", "-d", self.name, "apt-get", "install", "-y", "--reinstall", "/root/slow.deb")
        if not wait_until(lambda: bool(self.sh("dpkg --audit")), 30):
            raise RuntimeError("the slow package did not start")

    def publish(self) -> bool:
        self.sh(
            "docker inspect web >/dev/null 2>&1 || "
            "docker run -d --name web --restart always -p 8080:80 busybox:stable httpd -f -p 80"
        )
        probe = "exec 3<>/dev/tcp/127.0.0.1/8080 && exec 4<>/dev/tcp/::1/8080 && echo yes"
        return wait_until(lambda: self.sh(probe, check=False) == "yes", 60)

    def scenario(self) -> None:
        self.start()
        self.check("Control: the server is open before", "password" in self.methods() and self.logs_in("root"))
        watcher = subprocess.Popen(
            ["docker", "exec", "-i", self.name, "bash", "-c", WATCHER],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
        assert watcher.stdin and watcher.stdout
        watcher.stdin.write(f"{self.password}\n{DECOY}\n")
        watcher.stdin.close()
        watcher.stdout.readline()
        self.sh(f"sleep 2; : {DECOY}")

        self.wrong_key()
        self.resume()
        self.second_run()
        self.sh("pkill -f 'mapfile -t needles'", check=False)
        seen = set(watcher.stdout.read().splitlines())
        leaks = {line for line in seen if line.startswith("needle 0")}
        self.check("No secret in the processes", not leaks and seen != leaks, f"{leaks or 'decoy not seen'}")
        self.secrets_on_disk()
        self.repairs()
        self.restarts()

    def wrong_key(self) -> None:
        self.slow_upgrade()
        run = self.install("1-wrong-key", key="wrong")
        lock = self.sh(f"ls {SSHD} /etc/t3-firewall.nft 2>/dev/null; nft list tables | grep t3_cloud", check=False)
        self.check("Wrong key: the command fails", run.code > 0, f"code {run.code}")
        reached_handshake = self.sh(f"id {ADMIN} && passwd -S {ADMIN}", check=False)
        if not self.check("Wrong key: stopped after the account", " P " in reached_handshake, problems(run)):
            raise Stop
        self.check("Wrong key: nothing is locked", not lock and self.logs_in("root"), lock)

    def resume(self) -> None:
        run = self.install("2-cut", cut_at=CUT_AT)
        self.check("Cut in the middle", CUT_AT in run.text and run.code < 0, f"code {run.code}, {problems(run)}")
        run = self.install("3-resumed")
        self.check("Resumed to the end", run.code == 0, f"code {run.code}, {problems(run)}")
        if run.code not in (0, 76):  # 76: installed, but `verify` found a problem.
            raise Stop
        self.check(f"{ADMIN} uses sudo without a password", self.ssh(ADMIN, "sudo -n true").returncode == 0)
        self.check("A Docker port is published", self.publish())
        self.exposure("installed")

    def second_run(self) -> None:
        before = self.snapshot()
        run = self.install("4-second-run")
        after = self.snapshot()
        changed = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
        self.check("Second run: succeeds", run.code == 0, f"code {run.code}, {problems(run)}")
        self.check("Second run: zero change", not changed, f"{len(changed)}: {changed[:20]}")
        questions = [line for line in run.asked if APPLY.search(line) or "again" in line]
        self.check("Second run: no question about changes", not questions, f"{questions}")

    def secrets_on_disk(self) -> None:
        places = "/etc /root /home /run /tmp /var/tmp /var/log /var/lib/t3-cloud /var/backups /opt /usr/local"
        needle = self.password + "\n"
        files = self.sh(f"grep -rlsF -D skip -f /dev/stdin {places}", needle, check=False)
        journal = self.sh("exec 3<&0; journalctl --no-pager -o cat | grep -cF -f /dev/fd/3", needle, check=False)
        self.check("No secret on disk nor in the journal", not files and journal == "0", f"{files} {journal}")
        mode = self.sh("stat -c %a /root/.t3-cloud/.env /home/*/.t3-cloud/.env 2>/dev/null", check=False).split()
        self.check("The uploaded .env is 600", bool(mode) and set(mode) == {"600"}, f"{mode}")

    def repairs(self) -> None:
        self.sh("nft delete table inet t3_cloud")
        opened = [p for a in (self.ip, self.ip6) for p in (22, 8080) if self.bench.reaches(a, p)]
        self.check("Control: without the firewall, all is open", len(opened) == 4, f"{opened}")
        self.sh("nft -f /etc/t3-firewall.nft")
        rules = self.sh("nft list table inet t3_cloud")
        self.sh(
            "handle=$(nft -a list table inet t3_cloud | sed -n 's/.*546.*# handle //p') && "
            "chain=$(nft list table inet t3_cloud | sed -n 's/.*chain \\(.*\\) {/\\1/p') && "
            'nft delete rule inet t3_cloud "$chain" handle "$handle"'
        )
        self.sh(f"echo '{HAND_EDIT}' >>{SSHD}")
        self.sh(
            "old=$(apt-cache madison tailscale | awk 'NR == 2 { print $3 }') && "
            'DEBIAN_FRONTEND=noninteractive apt-get install -yqq --allow-downgrades "tailscale=$old"'
        )
        tailscale = self.sh("dpkg-query -W tailscale")
        self.slow_upgrade()
        run = self.install("5-repair")
        self.check("Repair: succeeds", run.code == 0, f"code {run.code}, {problems(run)}")
        self.check(
            "Repair: Tailscale is not upgraded under the session", self.sh("dpkg-query -W tailscale") == tailscale
        )
        self.check("Repair: the deleted rule is back", self.sh("nft list table inet t3_cloud") == rules)
        question = next((run.text.find(line) for line in run.asked if APPLY.search(line)), -1)
        shown = run.text.find(HAND_EDIT)
        self.check("Repair: the edited file is shown before the question", 0 <= shown < question, f"{shown} {question}")
        self.check("Repair: the edited file is replaced", HAND_EDIT not in self.sh(f"cat {SSHD}"))

    def restarts(self) -> None:
        self.sh("systemctl restart docker")
        self.check("The published port is back after dockerd", self.publish())
        self.exposure("dockerd restarted")
        docker("restart", self.name)
        self.booted()
        self.check(
            "Temporary files are on the disk after the restart", "tmpfs" not in self.sh("findmnt -no FSTYPE -T /tmp")
        )
        self.check("The published port is back after the restart", self.publish())
        self.exposure("server restarted")

    def test(self) -> None:
        try:
            self.scenario()
        except Stop:
            pass
        except Exception as error:
            self.check("Whole scenario", False, f"{type(error).__name__}: {error}")


def report(servers: list[Server]) -> bool:
    names = dict.fromkeys(name for server in servers for name in server.results)
    width = max(map(len, names), default=0)
    print("\n" + " " * width + "".join(f"  {server.distro:>12}" for server in servers))
    for name in names:
        marks = ({True: "✓", False: "✗", None: "-"}[server.results.get(name, (None,))[0]] for server in servers)
        print(name.ljust(width) + "".join(f"  {mark:>12}" for mark in marks))
    return all(passed for server in servers for passed, _ in server.results.values())


def main() -> int:
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    root = Path(tempfile.mkdtemp(prefix="t3c-tests-"))
    bench = Bench(root, f"t3c-tests-{os.getpid()}")
    servers = [Server(bench, distro) for distro in sys.argv[1:]]
    pool = ThreadPoolExecutor(max(len(servers), 1))
    agents = []
    passed = False
    try:
        agents = bench.prepare()
        list(pool.map(Server.test, servers))
        passed = report(servers)
    finally:
        bench.clean_up()
        pool.shutdown(cancel_futures=True)
        for agent in agents:
            agent.terminate()
            agent.wait()  # It deletes its socket on the way out, which would race with rmtree.
        if passed:
            shutil.rmtree(root)
        else:
            print(f"\nLogs: {root}")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
