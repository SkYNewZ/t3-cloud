# t3-cloud

`./t3-cloud`, run on the owner's Mac, turns a fresh Ubuntu 24.04, 26.04 or Debian 13 server into a private development machine for coding agents. The same command resumes, repairs, and changes nothing when all is well.

## Commands

- `make check`: linters, types, unit tests.
- `make verify DISTROS=debian:13`: `check`, then a real installation in a throwaway container (about 5 minutes). Without `DISTROS`: the three distributions, required before a merge.
- `git add` a new file before you test: only files Git knows are uploaded.
- `make fmt`: formats everything.

Never run `./t3-cloud` against the owner's server, and never read `.env`. Tests use `T3_CLOUD_ENV`.

## Layout

| Path | Role |
|---|---|
| `t3-cloud` | Mac side, bash 3.2: finds a connection, uploads, answers the handshakes, probes the ports |
| `install` | Server side, root: preflight, then each step in order |
| `stages/*.py` | pyinfra, run on the server itself: `base`, `access`, `lock`, `tools`, `user` |
| `files/` | What the stages deploy |
| `lib/ui.sh`, `lib/accounts.sh` | Shared helpers (bash 3.2 too); forge key, logins and skills |
| `verify` | Reads the real state of the server; exit 1 when something is broken |
| `tests/integration/run.py` | Drives the real `./t3-cloud` in a terminal |

## Run sequence

preflight → uv → `base` → `access` → admin password → Tailscale → handshake → `lock` → handshake → firewall enabled at boot → `tools` → `user` → forge key, logins, skills → `verify` → checks from the Mac.

## Invariants

- Nothing restricts access before the Mac has opened a new connection as the admin. The firewall is enabled at boot only after a second one, through it: until then a reboot opens the server again.
- The admin uses sudo without a password, and is the only account that does: `lock` removes every other such rule. It still has a password before `lock`, for the console of the provider.
- `files/AGENTS.md` is the note the agents read on the server. Keep it true when a stage changes what it says.
- The firewall filters before Docker's DNAT, in a table of its own. Never `flush ruleset`: it would remove Docker's rules.
- A run can be cut at any line. Decide on the real state, never on "the previous step did it" (`ensure` in `stages/common.py`).
- A second run proposes no change. pyinfra lists an operation with `_if` as possible, not as sure: `install` does not ask about it, so a file edited by hand must be handled by an operation without `_if`.
- Passwords and keys are typed on the server in masked prompts. They go through stdin or a root-only file in `/run`, never an argument, an environment variable or a log.
- `install` exits 76 when all is installed but `verify` found a problem. In `verify`, `todo` waits for the owner and `bad` is a fault.
- Do not call `timedatectl set-timezone`: in a privileged container it can shift the clock of the Docker host.
- The tests recognise prompts by their text: keep `password`, `[y/N]` and `s for later`, or change the patterns in `run.py`.
- The repository is public: no real address, e-mail, host or key. Examples use `alice`, `example.com` and the documentation ranges.
