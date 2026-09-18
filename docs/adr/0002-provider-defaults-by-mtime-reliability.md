# ADR 0002: Change-detection default is provider-derived (checksum when mtime is unreliable)

- Status: accepted
- Date: 2026-07-09

## Context

The tool decides when a local file needs re-uploading by comparing it to the cloud
copy. rclone offers two comparison modes: **mtime/size** (fast, reads no content) and
**checksum** (slower, hashes content).

Proton Drive's cloud side does not reliably store modification times (rclone Proton
Drive is Tier 4 / Beta; mtime-set is not working per the provider docs). A size+mtime
comparison against Proton will misfire: it re-uploads unchanged files and can miss
changed ones. Google Drive and other mature backends have reliable mtime, so
size+mtime is correct and faster there.

## Decision

Change-detection is a **per-folder `checksum: true|false` boolean whose default is
derived from the folder's target provider**:

- Provider with unreliable cloud mtime (currently **Proton Drive**) ⇒ default
  `checksum: true`.
- Provider with reliable mtime (Google Drive, others) ⇒ default `checksum: false`.

The per-folder value is **always overridable** in either direction, so a user can
accept Proton's mtime risk for speed, or force checksum on a Google Drive folder for
content-level comparison.

Provider defaults live in a **`provider_defaults:` section of the YAML** (visible,
documented, editable in the example config), not hard-coded in the tool.

## Consequences

- Correct change detection is the default for every provider "just works" — no user
  needs to know Proton's mtime quirk to back it up safely.
- New providers added later only need a `provider_defaults:` entry (and a noted mtime
  reliability); no per-provider code path.
- Checksum cost is real (it hashes content), so the override exists for users who
  knowingly want speed on an unreliable-mtime provider.
- The tool must know each provider's mtime reliability to derive the default — this
  is a small, documented data table, not logic.

## Alternatives considered

- Hard-code provider defaults silently: opaque, user can't see or fix them. Rejected.
- No provider defaults (fully explicit per folder): error-prone, easy to forget
  `checksum: true` for Proton and silently get wrong change detection. Rejected.
