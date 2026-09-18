# ADR 0003: Require a minimum rclone version (current floor 1.64)

- Status: accepted
- Date: 2026-07-09

## Context

The tool drives rclone as a subprocess. It depends on:
- Proton Drive support (added **v1.64.0**, Tier 4 / Beta) — a core provider.
- Stable primitives: `--checksum`, `--exclude-from` / `--exclude-if-present`,
  `listremotes --json`, `copy`, `--dry-run`.

Proton Drive's backend is still maturing (frequent bug-fix releases in the 1.7x line),
so the tool should not target an ancient rclone.

## Decision

The tool checks the installed rclone version at the start of **every command**
(`rclone version`, parsed). If it is below the documented **minimum (1.64)** the tool
refuses to run with a clear error telling the user what version to install. The floor
is a documented constant, bumped deliberately as the tool starts to depend on newer
behaviors.

## Consequences

- Fails fast and predictably on an rclone too old to support the configured providers,
  before any transfer starts.
- The floor is a single, visible, documented value — easy to raise, never silent.
- Every command pays one cheap `rclone version` subprocess call. Accepted trade-off for
  predictable pre-flight failure.

## Alternatives considered

- Warn only (not gate): a user could ignore the warning and hit confusing, provider-
  specific failures mid-run. Rejected.
- No version check at all: an old rclone on a machine with a Proton config would fail
  obscurely. Rejected.
