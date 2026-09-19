# Configuration reference

da-backup is driven by a single YAML file. The real config lives on your machine
(default `~/.config/backup/config.yaml`) and is **not** committed to the repo;
this repo ships [`config.example.yaml`](../config.example.yaml) as the template
and this document as the reference.

## Locating the config

Resolution order (first match wins):

1. `--config PATH` flag
2. `$BACKUP_CONFIG` environment variable
3. `~/.config/backup/config.yaml`

Create it by copying the example:

```sh
mkdir -p ~/.config/backup
cp config.example.yaml ~/.config/backup/config.yaml
```

Then set up the rclone remotes you reference, and pre-flight check:

```sh
backup validate
```

## Top-level keys

| Key | Type | Required | Meaning |
|---|---|---|---|
| `schema_version` | int | yes | Must be `1` (the current schema). Future bumps are forward-compatible. |
| `defaults` | map | no (but `remote` must be set somewhere) | Inherited by every folder. |
| `provider_defaults` | map | no | Per-provider derived options, keyed by rclone backend type. |
| `folders` | list | yes | The backup folders (may be empty; a warning is raised). |

Unknown keys are **rejected** by default (fail loudly on typos). Pass `--lenient`
to tolerate unknown keys.

## `defaults`

Each key in `defaults` may be overridden by the same key on a folder.

| Key | Meaning |
|---|---|
| `remote` | Default remote (`name:path`), e.g. `gdrive:ProjectData`. |
| `checksum` | `true`/`false`/`null`. `null` means "derive from provider default". |
| `exclude` | List of glob patterns (folder-root-relative), additive. |
| `exclude_logs` | Sugar → `*.log`. |
| `exclude_temp` | Sugar → `*.tmp *.swp *.swo *~ *.bak`. |
| `exclude_node_modules` | Sugar → `node_modules/**`. |
| `exclude_venv` | Sugar → `.venv/** venv/** __pycache__/** *.pyc .ipynb_checkpoints/**`. |
| `subfolder` | Subfolder-omission policy (see below). |

## A folder entry

```yaml
- name: ml-models          # REQUIRED; human label used in logs/summary
  path: ~/projects/ml/models   # REQUIRED; local source directory (~ is expanded)
  enabled: true              # optional, default true; false skips without losing config
  remote: proton:MLData      # optional; overrides defaults.remote
  checksum: true             # optional; overrides provider-derived default
  exclude:                   # optional; glob patterns, folder-root-relative, additive
    - "*.pkl"
    - "checkpoints/**"
  exclude_logs: true         # optional sugar keys (same as defaults)
  subfolder:                 # optional; overrides defaults.subfolder
    marker: .rclone_exclude
    rules: .backupignore
```

A folder with only `name` and `path` inherits every other option from
`defaults`.

## Omissions (exclusions)

Omissions are **additive-only**: da-backup always starts from "include
everything" and skips named things. There are no allowlists ("include only X").

Four sources compose, in effect order (all exclusions):

1. **`defaults.exclude`** patterns + sugar keys.
2. **folder `exclude`** patterns + sugar keys.
3. **Subfolder marker (A)** — a designated file whose *presence* skips the whole
   subfolder. Implemented natively via rclone `--exclude-if-present`. rclone
   discovers the marker as it walks the tree, so no path enumeration is needed.
4. **Subfolder rules file (B)** — a gitignore-style file whose *contents* are
   honoured, scoped to that subfolder. da-backup translates the rules and anchors
   them under the file's directory.

Glob patterns are **relative to each folder's root** and follow rclone's slash
rules: a pattern without a slash (e.g. `*.log`) matches that path element at any
depth; a pattern with a slash (e.g. `checkpoints/**`) matches that relative path.

### Subfolder omission in detail

- **Marker (A)**: default filename `.rclone_exclude`. Drop it into any subfolder
  to skip that entire subfolder. Override the name or disable per folder via
  `subfolder.marker` (`null` disables).

- **Rules file (B)**: default filename `.backupignore`. A gitignore-style file
  whose lines become exclusions, scoped to the directory containing it. Lines
  translate as:
  - `foo/` → `foo/**` (directory)
  - `bar`  → `bar` (a path element at any depth under this subfolder)
  - `*.bin` → `*.bin`
  - `#` comments and blank lines are ignored
  - `!` negation is **not supported** (the model is additive-only); such lines
    are dropped and recorded as a notice.

  Override the name or disable per folder via `subfolder.rules` (`null`
  disables). You may point `rules` at `.gitignore` if you want to reuse an
  existing convention.

**Choosing A vs B:** A for "skip this whole subfolder" (cheapest, native, no
file listing). B for "skip these specific files/subtrees inside this subfolder"
(content-aware). You can have both active at once.

## `provider_defaults`

Keyed by the rclone **backend type** string (the `type` field of a remote —
`drive`, `protondrive`, `s3`, …). Only `checksum` is modelled today.

`checksum` here is the **fallback** used when neither a folder nor `defaults`
sets `checksum` explicitly. A provider with unreliable cloud mtime should set
`checksum: true` so change detection compares content hashes (see ADR 0002).
Proton Drive is the known case.

```yaml
provider_defaults:
  protondrive:
    checksum: true
  drive:
    checksum: false
```

### Checksum resolution priority

For a folder, `checksum` is resolved in this order (first non-null wins):

1. `folder.checksum`
2. `defaults.checksum`
3. `provider_defaults[<remote's type>].checksum`
4. `false`

## Remotes

da-backup references remotes **by name** and never owns credentials. A remote
`gdrive:ProjectData` must already be defined in your rclone config
(`rclone config` → `rclone config file`). Use `backup validate` to confirm every
referenced remote exists and to see each remote's detected type.

If a referenced remote is missing, that folder is reported as
`[skip] remote '...' not found` with the exact `rclone config create` command to
run, and the run continues with the other folders.

> **Google Drive:** rclone's shared `client_id` is being retired in 2026. Create
> your own OAuth `client_id`/`client_secret` when setting up a Drive remote —
> it will outlast the shared one.

## Encryption (crypt remotes)

da-backup performs no encryption of its own; rclone does, via its built-in
`crypt` backend. A crypt remote wraps another remote and encrypts/decrypts
client-side, so the wrapped provider only ever stores ciphertext.

Set it up once in rclone, then reference the crypt remote like any other:

```sh
rclone config create gcrypt crypt remote=gdrive:Encrypted
```

```yaml
folders:
  - name: private-data
    path: ~/projects/private
    remote: gcrypt:PrivateData
```

Everything else — exclusions, marker/rules files, `--dry-run`, lockfile — works
unchanged, because all of it operates on the local (plaintext) side before
rclone encrypts. Restoring is the same trip in reverse, through the same remote:
`rclone copy gcrypt:PrivateData /restore/target` (run it manually; da-backup is
one-way by design, see ADR 0001).

**Checksum and crypt:** crypt remotes store no hashes, so `--checksum` degrades
to size-only comparison and can silently skip same-size changed files. The
derived default for crypt is therefore `checksum: false` (mtime/size), and
`backup validate` warns if an explicit setting forces it on (see ADR 0004).
Wrap crypt around mtime-reliable providers (`drive`, `s3`, `b2`, `onedrive`) —
crypt-over-Proton would have neither reliable mtime nor hashes. Crypt passwords
live in your rclone config; da-backup never sees them (it already refuses to
run non-interactively against a password-locked rclone config).

## Failure and state model

- A `run` processes every enabled folder (continue-and-report). Any failed or
  skipped folder makes the process exit non-zero; all folders are still attempted.
- No persistent per-file state is kept. Each run appends a short log under
  `<config dir>/logs/YYYY-MM-DD-HHMMSS.log`.
- A lockfile prevents two concurrent runs (the default config dir).
