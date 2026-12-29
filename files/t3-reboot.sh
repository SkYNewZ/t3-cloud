#!/bin/bash
# Reboots when an update asks for it and no agent works, or after 7 days of waiting.
# --agents prints the number of agent sessions written in the last 30 minutes, --dry-run prints the decision only.
set -euo pipefail

# A sub-agent counts as its parent session, and SQLite writes to the -wal file first.
agents() {
	find /home/*/.claude/projects /home/*/.codex/sessions /home/*/.gemini/antigravity-cli/conversations \
		-type f \( -name '*.jsonl' -o -name '*.db' -o -name '*.db-wal' \) -mmin -30 2>/dev/null |
		sed -E 's#/subagents/.*|\.jsonl$|\.db(-wal)?$##' | sort -u | wc -l || true
}

if [ "${1:-}" = --agents ]; then
	agents
	exit
fi

if [ ! -e /run/reboot-required ]; then
	echo 'no reboot: not required'
	exit
fi

# Each new kernel touches reboot-required again: the 7 days run from the first one.
since=/run/t3-reboot-since
[ -e "$since" ] || touch -r /run/reboot-required "$since"
waited=$(($(date +%s) - $(stat -c %Y "$since")))
active=$(agents)

if ((active > 0 && waited <= 7 * 86400)); then
	echo "no reboot: $active active agents, waiting for $((waited / 86400)) days"
	exit
fi
echo "reboot: $active active agents, waiting for $((waited / 86400)) days"
[ "${1:-}" = --dry-run ] || systemctl reboot
