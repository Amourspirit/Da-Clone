# AGENTS.md

## Setup

```sh
uv sync --extra dev
```

Package management is uv (see [uv.lock](uv.lock)); do not use `pip`.
Python 3.9+. Requires `rclone` on PATH (>= 1.64).

## Commands

- `uv run pytest` — run tests (testpaths = `tests`, pythonpath = `src`)
- `uv run pytest tests/test_schema.py` — single file
- `backup` — CLI entrypoint (`backup run`, `backup validate`, `backup version`)
- `backup run --dry-run` — preview without transferring

No linter, formatter, or typechecker is configured.

## Structure

```
src/da_backup/    — the tool (schema, config, exclusions, gitignore, rclone, runner, cli)
tests/            — pytest suite (one file per module)
docs/adr/         — decision records (0001 copy-not-sync, 0002 provider defaults, 0003 min version)
docs/CONFIG.md    — configuration reference
config.example.yaml — documented config template
CONTEXT.md        — domain glossary (read this before touching domain terms)
```

## Gotchas

- The real config lives at `~/.config/backup/config.yaml` — machine-specific paths + remote names, never committed.
- `copy`, not `sync` — no operation deletes cloud data (ADR 0001).
- Provider defaults drive checksum behavior (Proton ⇒ checksum on, Google Drive ⇒ off). Folder-level overrides provider.
- Lockfile (`.backup.lock`) prevents overlapping runs.
