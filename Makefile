SHELL := bash
DISTROS ?= debian:13 ubuntu:24.04 ubuntu:26.04
SCRIPTS := t3-cloud install verify $(wildcard lib/*.sh .claude/hooks/*.sh files/*.sh)

.PHONY: verify check test integration fmt

verify: check integration

check:
	uv run --locked ruff format --check
	uv run --locked ruff check
	uv run --locked ty check
	uv run --locked shfmt -d $(SCRIPTS)
	uv run --locked shellcheck -x $(SCRIPTS)
	uv run --locked pytest -q

test:
	uv run --locked pytest -q

# Installs on throwaway systemd containers, one per distribution, in parallel.
integration:
	uv run --locked python tests/integration/run.py $(DISTROS)

fmt:
	uv run --locked ruff format
	uv run --locked ruff check --fix
	uv run --locked shfmt -w $(SCRIPTS)
