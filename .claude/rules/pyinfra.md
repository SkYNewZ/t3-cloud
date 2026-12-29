---
paths: ["stages/**", "install"]
---

- Before you write an operation or a fact, read its page from https://docs.pyinfra.com/en/latest/llms.txt. Signatures change between versions; the pinned one is in `pyproject.toml`.
- pyinfra reads every fact before it changes anything. A plain `if` on a state that an earlier operation of the same stage changes sees the old state: use `_if=lambda: ...`, or put the two in separate stages.
- `op.did_change` is lost when a run is cut between the change and its reload. Repair on the real state with `ensure` (`stages/common.py`), not with `_if`: `install` does not ask the owner about an operation that has an `_if`.
- `server.shell` always counts as a change. Use `ensure`, or a second run no longer reports zero change.
- pyinfra runs on the server itself (`@local`) under the real `sudo`. Never use `_sudo_password` or a remote inventory: the password then shows in the process arguments of the server.
- No secret goes through a stage, an argument or an environment variable. `install` reads it in a masked prompt and passes it on stdin, or in a root-only file under `/run` that it deletes.
