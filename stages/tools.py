"""Docker, GitHub CLI, mise and Skills Manager, for every account."""

from pyinfra.operations import apt, files, server, systemd

from stages.common import ADMIN, ARCH, CODENAME, DISTRO, FILES, is_true

SKILLS_MANAGER = "https://github.com/xingkongliang/skills-manager/releases/download/v1.51.0/skills-manager-cli-Linux-"
SKILLS_MANAGER_ASSET, SKILLS_MANAGER_SHA256 = {
    "amd64": ("x64", "eec6e7b33f67a9130f08ba933ddf726a98cf1db2b792c64b95d9730949275988"),
    "arm64": ("arm64", "65a8ea7c7b58b674a4ce38106960c26e7d80809aa623e03a4676cbc20b566bc7"),
}[ARCH]

PACKAGES = [
    "docker-ce",
    "docker-ce-cli",
    "containerd.io",
    "docker-buildx-plugin",
    "docker-compose-plugin",
    "gh",
    "mise",
]

docker = f"https://download.docker.com/linux/{DISTRO}"
for name, key, extension, uri, suite, component in (
    ("docker", f"{docker}/gpg", "asc", docker, CODENAME, "stable"),
    (
        "github-cli",
        "https://cli.github.com/packages/githubcli-archive-keyring.gpg",
        "gpg",
        "https://cli.github.com/packages",
        "stable",
        "main",
    ),
    ("mise", "https://mise.jdx.dev/gpg-key.pub", "asc", "https://mise.jdx.dev/deb", "stable", "main"),
):
    keyring = f"/etc/apt/keyrings/{name}.{extension}"
    files.download(name=f"Key of the {name} repository", src=key, dest=keyring, mode="644")
    apt.sources_file(
        name=f"{name} repository",
        filename=name,
        uris=uri,
        suites=suite,
        components=component,
        architectures=ARCH,
        signed_by=keyring,
    )

# Written before Docker is installed, so that its first start already uses it.
daemon = files.put(name="Docker settings", src=str(FILES / "docker-daemon.json"), dest="/etc/docker/daemon.json")

# On the packages rather than on the repository files: a run cut between the two still refreshes the index.
if not is_true(f"dpkg -s {' '.join(PACKAGES)}"):
    apt.update(name="Package index with the new repositories", _retries=30, _retry_delay=10)
apt.packages(name="Docker, GitHub CLI and mise", packages=PACKAGES, wait_for_lock=600)
systemd.service(name="Docker service", service="docker.service", running=True, enabled=True)

loaded = "docker info --format '{{.LiveRestoreEnabled}} {{.LoggingDriver}}' | grep -qx 'true local'"
if is_true("systemctl is-active docker") and (daemon.will_change or not is_true(loaded)):
    systemd.service(name="Docker settings loaded", service="docker.service", restarted=True)

server.user(name="Docker without sudo for the admin", user=ADMIN, groups=["docker"], append=True)

apt.packages(
    name="Libraries skills-manager-cli links to",
    packages=["libwebkit2gtk-4.1-0"],
    no_recommends=True,
    wait_for_lock=600,
)
files.download(
    name="skills-manager-cli",
    src=SKILLS_MANAGER + SKILLS_MANAGER_ASSET,
    dest="/usr/local/bin/skills-manager-cli",
    sha256sum=SKILLS_MANAGER_SHA256,
    mode="755",
)
