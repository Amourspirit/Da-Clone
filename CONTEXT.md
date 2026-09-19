# CONTEXT — Project Data Back-up Tool (working name)

Glossary of the domain. No implementation detail here — that belongs in ADRs and code.

## Core concepts

- **Backup job** — a single run of the tool that walks the configured folders and copies
  their contents to the configured provider remotes, in the direction local → cloud.

- **Local is source of truth** — the local filesystem is always authoritative. The cloud
  is a mirror/copy. Cloud-side edits never flow back to local. (Settled.)

- **Backup folder** — a local directory listed in the main configuration that is eligible
  for backup. Each backup folder carries its own folder configuration.

- **Folder configuration** — the per-backup-folder options: which remote(s) it targets
  (overriding the default), exclusion patterns, and subfolder-omission policy.

- **Default configuration** — the top-level options in the main config (default provider
  remote, default exclusions, default subfolder policy) that a folder inherits unless it
  overrides them.

- **Remote** — a named rclone provider connection (e.g. `gdrive:ProjectData`,
  `proton:ProjectData`). The tool references remotes by name; it does not own credentials.

- **Provider** — a cloud storage backend rclone supports (Google Drive, Proton Drive, …).
  A provider is addressed through one or more remotes. New providers are supported purely
  by naming a new remote — no tool code change is required.

- **Crypt remote** — a remote of type `crypt` that wraps another remote and
  encrypts/decrypts client-side (rclone's built-in encryption layer). Not a Provider:
  the wrapped provider only ever stores ciphertext. Referenced like any other remote;
  the tool performs no encryption of its own.

- **Omission / exclusion** — a rule that causes matching files or folders to be skipped.
  Omissions are **additive-only**: the model starts from "include everything" and skips
  named things. There are no allowlists ("include only X").

- **Global omission** — an exclusion pattern defined in the default (top-level) config that
  applies to every backup folder.

- **Folder omission** — an exclusion pattern defined within a single backup folder's
  configuration; applies to that folder and its subtree.

- **Subfolder omission** — a mechanism for a subfolder (at any depth) to declare that it
  (or parts of it) should be skipped. Realised two ways (Settled: both are supported):
  - **Marker-based (A)** — the presence of a designated marker file in a subfolder causes
    the whole subfolder to be skipped.
  - **Rules-based (B)** — a designated rules file (gitignore-style) in a subfolder whose
    contents are honoured to skip specific files/subtrees within that subfolder.

- **Marker file** — a designated file (e.g. `.rclone_exclude`) whose *presence* (not
  contents) triggers a whole-subfolder skip.

- **Rules file** — a designated file (e.g. a `.gitignore`-style file) whose *contents*
  are translated into per-file/subtree omissions, scoped to that subfolder.

- **Main configuration** — the single YAML file holding the schema version, default
  configuration, and the ordered list of backup folders with their folder configurations.

- **Schema version** — a field in the main configuration identifying the config schema
  revision, enabling forward compatibility (old files still parse; new providers need no
  schema change).

- **Change detection** — how the tool decides a local file differs from its cloud copy
  and needs re-uploading. Two modes: **mtime/size** (fast, default) and **checksum**
  (slower, compares content hashes). Some providers (notably Proton Drive) have
  unreliable mtime on the cloud side, so **checksum is the correct default for them**.

- **Provider default** — a per-provider set of transfer options the tool applies
  automatically for any folder targeting that provider's remote, independent of the
  folder's own options (e.g. Proton ⇒ checksum; Google Drive ⇒ checksum off, trash
  on). Provider defaults are overridden by folder-level options.

- **Validation** — a pre-run check (separate from `run`) that confirms every referenced
  remote exists in the rclone config, every local folder path exists, and the config
  schema is parseable. Uses `rclone listremotes --json` to enumerate available remotes.
