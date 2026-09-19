# da-backup

One-way, local→cloud backup of project data (the files *not* in your repo),
driven by a versioned YAML config and backed by [rclone](https://rclone.org/).

Backs up to the cloud with `rclone copy` — **additive, never deletes**
(see [ADR 0001](docs/adr/0001-one-way-copy-not-sync.md)). Configure which
folders back up, to which provider remote, what to exclude, and let per-subfolder
marker/rules files fine-tune omissions.

## Why the shape it has

- **One-way, local is source of truth.** Local files are authoritative; the cloud is a
  copy. Cloud-side edits never flow back.
- **`copy`, not `sync`.** No operation can delete cloud data. See ADR 0001.
- **Remotes referenced by name, never owned.** Works with any rclone you already have;
  supporting a new provider requires *zero* code changes — just name a new remote.
- **Versioned YAML schema.** `schema_version` + strict unknown-key checking; new providers
  need no schema change.
- **Provider-derived checksum.** Proton Drive's mtime is unreliable, so it defaults to
  `--checksum`; Google Drive uses fast size+mtime. Overridable per folder. See ADR 0002.
- **Minimum rclone version gate** at 1.64 (Proton's floor). See ADR 0003.

## Install

Package management uses [uv](https://docs.astral.sh/uv/):

```sh
uv sync --extra dev      # creates .venv, editable install + test deps
```

Requires Python 3.9+ and an rclone on `PATH` (>= 1.64; `rclone --version` to check).

## Quick start

```sh
# 1. Point a remote at a configured provider (do this once, in rclone):
rclone config                                  # or: rclone config create gdrive:ProjectData drive

# 2. Create your config:
mkdir -p ~/.config/backup
cp config.example.yaml ~/.config/backup/config.yaml
# edit ~/.config/backup/config.yaml (folders, paths, remotes, exclusions)

# 3. Pre-flight check (paths + remotes + derived defaults):
backup validate

# 4. Run:
backup run                    # all enabled folders (continue-and-report)
backup run --dry-run          # preview a large run
backup run --folder ml-models # a single folder

# Inspect tool + rclone versions:
backup version
```

## Commands

| Command | Purpose |
|---|---|
| `backup run` | Back up all enabled folders with `rclone copy`. |
| `backup run --folder NAME` | Back up one folder. |
| `backup run --dry-run` | Preview without transferring. |
| `backup validate` | Pre-flight: rclone version gate, local paths, remotes, derived defaults. |
| `backup version` | Show tool and rclone versions. |

Global flags: `--config PATH`, `--lenient` (tolerate unknown config keys), `-v/--verbose`.

## Configuration

See [docs/CONFIG.md](docs/CONFIG.md) for the full reference and
[`config.example.yaml`](config.example.yaml) for a documented template.

The real config is **not** committed (it carries machine-specific paths and
provider remote names). The repo ships the example and the reference instead.

## Subfolder omissions

Two complementary mechanisms, both on by default (overridable/`null` per
folder — see the config reference):

- **Marker** (default `.rclone_exclude`) — a subfolder containing this file is
  skipped whole (native rclone `--exclude-if-present`).
- **Rules file** (default `.backupignore`) — a gitignore-style file whose contents
  are honoured, scoped to that subfolder.

## Extending to new providers

No code change. Define the rclone remote (once it exists in rclone), reference
its name in the YAML, and — if its cloud-side mtime is unreliable — add a
`provider_defaults: <type>: {checksum: true}` line.

## Repo layout

```
src/da_backup/       # the tool
  schema.py          # config data model + validation (versioned, strict)
  config.py          # config location + loading + effective-option resolution
  exclusions.py      # compose omissions -> rclone flags / exclude-from file
  gitignore.py       # gitignore-style rules -> rclone patterns
  rclone.py          # subprocess wrapper (version, remotes, copy)
  runner.py          # run orchestration + validation
  cli.py             # run / validate / version
config.example.yaml  # documented template (copy to ~/.config/backup/config.yaml)
docs/CONFIG.md       # configuration reference
docs/adr/            # decisions (0001 copy, 0002 provider defaults, 0003 min version)
CONTEXT.md           # domain glossary
tests/               # pytest suite
```

## Notes

- A `run` is continue-and-report: every enabled folder is attempted; any failure
  makes the process exit non-zero. A lockfile prevents overlapping runs.
- Each run appends a short log under `~/.config/backup/logs/`.
- No per-file state is persisted between runs.
