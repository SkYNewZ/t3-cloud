# shellcheck shell=bash
# Output and small helpers shared by the scripts. Must stay compatible with bash 3.2 (macOS).

if [ -t 1 ]; then
	bold=$'\033[1m' red=$'\033[31m' green=$'\033[32m' yellow=$'\033[33m' reset=$'\033[0m'
else
	bold='' red='' green='' yellow='' reset=''
fi

title() { printf '\n%s%s%s\n' "$bold" "$1" "$reset"; }
info() { printf '  %s\n' "$1"; }
ok() { printf '  %s✓%s %s\n' "$green" "$reset" "$1"; }
todo() { printf '  %s→%s %s\n' "$yellow" "$reset" "$1"; }
bad() { printf '  %s✗%s %s\n' "$red" "$reset" "$1" >&2; }
die() {
	bad "$1"
	exit 1
}
have() { command -v "$1" >/dev/null 2>&1; }

# Runs a command as the admin account, in its login shell and with its systemd user session. Keeps the terminal.
# Usage: as_admin 'claude --version'
as_admin() {
	runuser -l "$ADMIN_USER" -c "export XDG_RUNTIME_DIR=/run/user/$(id -u "$ADMIN_USER"); $1"
}

# Loads .env, and stops on a missing value.
load_settings() {
	[ -f "$1" ] || die "Fichier $1 absent : copie .env.example vers .env et remplis-le."
	set -a
	# shellcheck disable=SC1090
	. "$1"
	set +a
	local name
	for name in SERVER_ADDRESS SERVER_NAME ADMIN_USER RESCUE_IP SSH_PUBLIC_KEY GIT_NAME GIT_EMAIL TAILSCALE_TAG TAILNET HARNESS_REPO SKILLS_REPO; do
		[ -n "${!name:-}" ] || die "$name est vide dans $1."
	done
}
