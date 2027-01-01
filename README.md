# t3-cloud

One command on your Mac turns a fresh Ubuntu 24.04, Ubuntu 26.04 or Debian 13 server (amd64 or arm64) into a private
development machine for coding agents: Claude Code, Codex and Antigravity, with Docker, GitHub CLI, mise, Git with
signed commits, your agent configuration and your skills.

From the Internet, only port 22 answers, and only to one address: yours. Published Docker ports are refused too, in
IPv4 and IPv6. Everything else goes through Tailscale.

Agents have full control of the server: the admin account uses `sudo` without a password, so that they install what they
miss. Keep nothing there that they must not read or break. [`files/AGENTS.md`](files/AGENTS.md) is the note that tells
them where they run; each run copies it for Claude Code, Codex and Antigravity.

## Use

```bash
cp .env.example .env   # then fill it in
./t3-cloud
```

The same command resumes an interrupted run, repairs what changed, and does nothing when all is well. It shows a file
edited by hand on the server, and asks, before it replaces it.

You need a server that accepts your SSH key, or the root password given by the provider (if it has expired, change it
first with `ssh root@<address>`). Run the command from the address in `RESCUE_IP`, or through Tailscale once the server
is on it: it refuses to start from anywhere else, because the firewall would cut you off.

## Fill in `.env`

[`.env.example`](.env.example) explains each value. The ones to get right:

| Value | What to put |
|---|---|
| `SERVER_ADDRESS`, `SERVER_NAME` | The public address of the server, and the name it takes |
| `RESCUE_IP` | Your own public IPv4 address (`curl -4 https://ifconfig.me`). It should be a fixed one |
| `SSH_PUBLIC_KEY` | The public key whose private half is in your SSH agent |
| `SSH_IDENTITY_AGENT` | The socket of that agent, when it is not the usual one (1Password, for example) |
| `TAILSCALE_TAG`, `TAILNET` | A tag that exists in your tailnet policy, and the name of the tailnet |
| `FORGE_HOST` | Your private Git forge. Empty: skipped |
| `HARNESS_REPO` | Readable without a login: it is cloned before you log in to GitHub |
| `SKILLS_REPO` | An `https` or `ssh` URL, cloned after the GitHub login. It may be private |

`.env` holds no password and no token, but it describes your network: Git ignores it, keep it that way.

## What you will be asked

| Question | If you press Enter |
|---|---|
| The password of the admin account, twice. Only for the console of your provider: `sudo` does not ask for it | Asked again: it is required |
| A Tailscale auth key: one-off, not ephemeral, pre-approved, with your tag | Later |
| To add the server's SSH key to your forge, for access and for signing | Checks that the key works |
| To log in to GitHub, the forge, Claude Code, Codex and Antigravity | Starts the login. `s`: later |

During the GitHub login, `gh` also asks to set itself up as the Git credential helper: press Enter.

What you put off is listed at the end. Run `./t3-cloud` again to do it.

## Left to do by hand

- In Tailscale: declare the tag, and allow yourself to reach it, SSH included.
- From a phone on 4G, check that port 22 of the public address does not answer.
- Set up backups. None are configured.
- If your address changes: update `RESCUE_IP`, then run `./t3-cloud` through Tailscale.

Each run ends with `verify`, which checks the real state of the server. To run it alone, there:
`sudo bash ~/.t3-cloud/verify`, once a second `./t3-cloud` has copied it to the admin account. `--commit-test` adds a
signed commit and an attack on a published port.

## Locked out

Nothing is locked until a new connection as the admin account has worked. The firewall starts at boot only after another
one has worked through it: if the first installation stops in between, a reboot opens the server again.

Later, try Tailscale first (`ssh <admin>@<server>.<tailnet>`). If that fails too, open the console on your provider's
website and log in with the admin account and its password:

```bash
sudo nft delete table inet t3_cloud        # opens the firewall until the next boot
sudo systemctl disable t3-firewall         # and after it
sudo rm /etc/ssh/sshd_config.d/00-t3-cloud.conf && sudo systemctl reload ssh   # sshd back to its own settings
```

Every port is then open to the Internet. Correct `.env` and run `./t3-cloud` right away: it locks the server again.

## Credentials on the server

A server without a desktop has no keychain. The logins of the agents and of `gh` are plain files in the admin account,
and its SSH key has no passphrase, so that agents can work and sign commits while you are away.

- Whoever gets that account, root, the disk or a snapshot of it gets these credentials. So does any agent you run there.
- The admin account is in the `docker` group, which amounts to root without a password.
- Give this server its own keys and logins, with the least access that works, so that you can revoke them alone. If in
  doubt, revoke them at GitHub, the forge, Anthropic, OpenAI, Google and Tailscale.

## Tests

`make verify` runs the linters, then installs on one throwaway systemd container per distribution (`DISTROS=debian:13`
for one). It needs [uv](https://docs.astral.sh/uv/) and Docker, on a machine that can reach the addresses of containers
(Linux, or OrbStack on a Mac). Git must know a new file (`git add`) for it to be uploaded.

It cuts an installation and resumes it, uses a wrong key, deletes a rule, edits a file, restarts Docker and the server,
and attacks from another container. Containers do not prove:

- a real boot: kernel, disks, RAID, swap, clock, nightly reboot;
- what the provider adds: its images, cloud-init, its own firewall;
- Tailscale, the logins, the forge and the skills, all answered "later".
