# shellcheck shell=bash
# Steps that need the owner: forge key, logins, skills. Sourced by `install` after ui.sh, which defines `later`.
# None of them stops the installation: what is not done is listed at the end.

# --pty: the login commands get a real terminal, and Ctrl-C stops them without stopping the installation.
admin_terminal() { runuser -l "$ADMIN_USER" --pty -c "$1"; }

admin_can() { as_admin "$1" >/dev/null 2>&1 </dev/null; }

# ssh exits with 255 on its own errors, a refused key included. Any other code comes from the forge, after the key.
# `true`: a forge that only serves Git refuses a shell, and ssh exits with 255 for that too.
forge_ssh() {
	local code=0
	as_admin "ssh -T -o BatchMode=yes -o ConnectTimeout=10 -o StrictHostKeyChecking=accept-new git@$FORGE_HOST true" 2>&1 </dev/null || code=$?
	[ "$code" -ne 255 ]
}

git_key() {
	local answer output
	[ -n "${FORGE_HOST:-}" ] || return 0
	title "SSH key on $FORGE_HOST"
	if forge_ssh >/dev/null; then
		ok "The forge accepts the key of this server"
		return
	fi
	info "Add this key on the forge, in My account → Tokens and keys, twice: for access and for signing."
	printf '\n%s\n\n' "$(as_admin 'cat ~/.ssh/id_ed25519.pub')"
	info "Fingerprint: $(as_admin 'ssh-keygen -lf ~/.ssh/id_ed25519.pub')"
	read -r -p "  Enter when it is done, s for later: " answer || answer=s
	if [ "$answer" != s ]; then
		if output=$(forge_ssh); then
			ok "The forge accepts the key of this server"
			return
		fi
		bad "The forge refuses the key: $output"
	fi
	later "Add the SSH key of this server on $FORGE_HOST (access and signing), then run ./t3-cloud again."
}

# Usage: login NAME TEST COMMAND
login() {
	local answer
	if admin_can "$2"; then
		ok "$1: already logged in"
		return
	fi
	read -r -p "  $1: Enter to log in, s for later: " answer || answer=s
	if [ "$answer" != s ]; then
		admin_terminal "$3" || true
		if admin_can "$2"; then
			ok "$1: logged in"
			return
		fi
		bad "$1: the login did not complete"
	fi
	later "Log in to $1: run ./t3-cloud again, or '$3' on the server."
}

logins() {
	title "Logins"
	login GitHub "gh auth status --hostname github.com" \
		"gh auth login --hostname github.com --git-protocol https --web"
	if admin_can "gh auth status --hostname github.com"; then
		as_admin "gh auth setup-git --hostname github.com" || later "Connect Git to GitHub: 'gh auth setup-git' on the server."
	fi
	if [ -n "${FORGE_HOST:-}" ]; then
		login "$FORGE_HOST" "gh auth status --hostname $FORGE_HOST" \
			"gh auth login --hostname $FORGE_HOST --git-protocol ssh --skip-ssh-key --web"
	fi
	login "Claude Code" "claude auth status" "claude auth login"
	login Codex "codex login status" "codex login --device-auth"
	login Antigravity "agy login --status" "agy login --no-browser"
}

# Usage: ponytail AGENT TEST COMMAND
ponytail() {
	if admin_can "$2"; then
		ok "Ponytail for $1: already installed"
	elif as_admin "$3" </dev/null; then
		ok "Ponytail for $1: installed"
	else
		bad "Ponytail for $1: the installation failed"
		later "Install Ponytail for $1: run ./t3-cloud again."
	fi
}

skills() {
	local start
	title "Skills"
	ponytail "Claude Code" \
		"claude plugin list --json | jq -e 'any(.[]; .id == \"ponytail@ponytail\")'" \
		"claude plugin marketplace add DietrichGebert/ponytail && claude plugin install ponytail@ponytail --scope user"
	ponytail Codex \
		"codex plugin list --json | jq -e 'any(.installed[]; .pluginId == \"ponytail@ponytail\")'" \
		"codex plugin marketplace add DietrichGebert/ponytail && codex plugin add ponytail@ponytail"
	ponytail Antigravity \
		"agy plugin list --json | jq -e 'any(.[]; .name == \"ponytail\")'" \
		"agy plugin install https://github.com/DietrichGebert/ponytail"

	if ! admin_can "gh auth status --hostname github.com"; then
		todo "Skills library: waits for the GitHub login"
		later "Restore the skills: log in to GitHub, then run ./t3-cloud again."
		return
	fi
	if ! admin_can "skills-manager-cli --json git status | jq -e .is_repo" &&
		! as_admin "skills-manager-cli --json git clone '$SKILLS_REPO'" </dev/null >/dev/null; then
		bad "The skills library could not be cloned"
		later "Restore the skills from $SKILLS_REPO: run ./t3-cloud again."
		return
	fi
	# Through the unit, which runs pull.sh then pull-skills.sh: it also clears a failure from before the library existed.
	start=$(date +%s)
	if as_admin "systemctl --user start claude-code-setup.service"; then
		ok "Skills deployed"
	else
		bad "The skills could not be deployed:"
		journalctl _SYSTEMD_USER_UNIT=claude-code-setup.service --since "@$start" -o cat --no-pager >&2
		later "Deploy the skills: run ./t3-cloud again."
	fi
}
