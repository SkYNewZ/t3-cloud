#!/bin/bash
# Greeting printed by pam_motd at each login, as root: every source that may hang has a timeout, and the exit code is 0.
export LC_ALL=C

read -r load _ </proc/loadavg
read -r up _ </proc/uptime
up=${up%.*}
if ((up >= 86400)); then
	up="$((up / 86400)) days"
elif ((up >= 3600)); then
	up="$((up / 3600)) hours"
else
	up="$((up / 60)) minutes"
fi

read -r size used < <(timeout 0.3 df -B1 --output=size,pcent / | tail -n 1)
disk="${used:-?} of $((${size:-0} / 1000000000))GB"
read -r memory swap < <(awk '
	{ kb[$1] = $2 }
	END {
		total = kb["SwapTotal:"]
		printf "%.0f%% %.0f%%\n", 100 - 100 * kb["MemAvailable:"] / kb["MemTotal:"], total ? 100 - 100 * kb["SwapFree:"] / total : 0
	}' /proc/meminfo)

containers=none
if [ -S /run/docker.sock ]; then
	containers=$(timeout 0.4 docker ps -q 2>/dev/null) && containers=$(wc -w <<<"$containers") || containers='?'
fi
agents=$(timeout 0.3 /usr/local/sbin/t3-reboot --agents) || agents='?'
tailscale=$(ip -4 -o address show dev tailscale0 2>/dev/null | awk '{ sub("/.*", "", $4); print $4; exit }')

# shellcheck source=/dev/null
. /etc/os-release
kernel=$(uname -r)
kernel=$(cut -d. -f1,2 <<<"${kernel%%-*}")
printf 'Welcome to %s (%s %s, Linux %s %s)\n\n' "$(uname -n)" "${ID^}" "$VERSION_ID" "$kernel" "$(uname -m)"
printf '  System information as of %s\n\n' "$(date '+%a %b %d %H:%M %Z %Y')"
row() { printf '  %-13s %-14s %-15s %s\n' "$@"; }
row 'System load:' "$load" 'Uptime:' "$up"
row 'Usage of /:' "$disk" 'Containers:' "$containers"
row 'Memory usage:' "$memory" 'Active agents:' "$agents"
row 'Swap usage:' "$swap" 'Tailscale:' "${tailscale:-not connected}"

[ -s /var/lib/t3-cloud/updates ] && printf '\n%s updates can be applied immediately.\n' "$(</var/lib/t3-cloud/updates)"

if [ -e /run/reboot-required ]; then
	since=/run/reboot-required
	[ -e /run/t3-reboot-since ] && since=/run/t3-reboot-since
	days=$((($(date +%s) - $(stat -c %Y "$since")) / 86400))
	if ((days < 7)); then forced="forced in $((7 - days))"; else forced='forced at 04:30'; fi
	printf '\n*** System restart required (%s days, %s) ***\n' "$days" "$forced"
fi
echo
exit 0
