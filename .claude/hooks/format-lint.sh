#!/usr/bin/env bash
# PostToolUse(Edit|Write): formats the edited file, then hands the remaining lint errors back to Claude (exit 2).
f=$(jq -r '.tool_input.file_path // empty' 2>/dev/null)
cd "${CLAUDE_PROJECT_DIR:-.}" || exit 0
case "$f" in "$PWD"/*) ;; *) exit 0 ;; esac
[ -f "$f" ] && [ -d .venv/bin ] || exit 0
bin=.venv/bin
case "$f" in
*.py)
	"$bin/ruff" format -q "$f"
	log=$("$bin/ruff" check -q --fix "$f" 2>&1) && exit 0
	;;
*)
	[[ "$f" == *.sh ]] || head -n 1 "$f" | grep -q '^#!.*bash' || exit 0
	"$bin/shfmt" -w "$f" 2>/dev/null
	log=$("$bin/shellcheck" -x "$f" 2>&1) && exit 0
	;;
esac
printf '%s\n' "$log" | head -n 40 >&2
exit 2
