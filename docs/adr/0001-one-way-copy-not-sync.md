# ADR 0001: One-way backup uses `rclone copy`, not `sync`

- Status: accepted
- Date: 2026-07-09

## Context

The tool backs up local project data (files not in the repo) to cloud providers
(Proton Drive, Google Drive, …). Local is always the source of truth. The core
question is which rclone verb drives the local→cloud transfer, and what happens
on the cloud side when a local file is deleted or renamed.

Two candidates:

- `rclone sync local cloud` — makes the cloud an exact mirror. A local delete or
  rename is propagated: the cloud copy is deleted/renamed. This is powerful but
  means a misconfigured path or a `rm -rf` locally could delete the *only* cloud
  copy of data.
- `rclone copy local cloud` — adds/updates cloud files but **never deletes**
  anything from the cloud. Orphaned cloud copies accumulate, but no operation can
  destroy cloud data.

## Decision

Use **`rclone copy` (additive, never deletes)** as the only transfer verb.

The tool does not implement deletion propagation at all. There is no `sync`
mode, no `delete_remote` opt-in, no mirror semantics.

## Consequences

- **Safety**: no operation the tool performs can delete cloud data. The
  catastrophic "mirror an empty/wrong local dir into the cloud" failure class is
  eliminated by construction, not by a default that the user must remember to keep
  safe.
- **Cost**: files deleted locally persist on the cloud as orphans. The user accepts
  this as the price of a non-destructive backup. Orphan reclamation is out of
  scope for v1.
- **Simplicity**: the run logic is "copy, report, exit" — no mirror diffing, no
  rename tracking, no dangerous flag surface. `--dry-run` is retained for
  previewing large uploads, not as a deletion safety net.
- **Future option**: a separate `sync` mode can be added later behind an explicit
  per-folder opt-in; the additive schema (local → cloud, one remote per folder)
  already supports it without rework.

## Alternatives considered

- `sync` with per-folder `delete_remote` opt-in (default `false`): more powerful,
  but the destructive path exists and a future `true` setting is a footgun.
  Rejected: not worth the complexity for a backup tool whose whole reason to
  exist is non-loss.
- Plain `copy` but with an rclone `--delete-during` trick: equivalent risk to
  `sync`, worse (less discoverable). Rejected.
