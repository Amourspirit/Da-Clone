# ADR 0004: Crypt remotes default checksum off (and warn when overridden on)

- Status: accepted
- Date: 2026-09-19

## Context

rclone's `crypt` backend wraps another remote and encrypts/decrypts client-side,
so an untrusted provider only ever stores ciphertext. A crypt remote is just
another remote to da-backup — it needs no special code path to transfer through.

Change detection, however, behaves differently behind a crypt layer. Per the
rclone crypt docs:

- **Crypt stores no hashes.** "Use the `rclone cryptcheck` command to check the
  integrity of an encrypted remote instead of `rclone check` which can't check
  the checksums properly." With `--checksum`, rclone degrades to size-only
  comparison against a hashless remote — which in a backup tool can **silently
  skip changed files** of equal size.
- **Crypt stores mtime via the wrapped remote**, so mtime/size comparison
  inherits the wrapper's reliability.

This inverts ADR 0002's asymmetry: Proton Drive (reliable mtime lost ⇒ checksum
on) versus crypt (hashes unavailable ⇒ checksum off). Both defaults exist
because the two failure modes are mirror images.

## Decision

- The built-in derivation treats `crypt` like every other unknown type: the
  `checksum` fallback is **`false`** (mtime/size change detection). No
  `provider_defaults` entry is required.
- `backup validate` emits a **warning** (not an error) when a folder's effective
  checksum resolves to `true` against a `crypt` remote — via folder override,
  `defaults.checksum`, or `provider_defaults.crypt` — naming the risk and the
  fix. Explicit user config is never silently rewritten; the run still proceeds.

## Consequences

- A crypt remote works with zero configuration beyond creating it in rclone
  (`rclone config create <name> crypt remote=<wrapped:path>`) and referencing it.
- The checksum-on-crypt footgun is surfaced at pre-flight, where it is cheapest.
- Users should wrap crypt around **mtime-reliable** providers (drive, s3, b2,
  onedrive). Crypt-over-Proton has neither usable hashes nor reliable mtime —
  documented, not detected. (Upgrade path: read the wrapped remote's type via
  `rclone config dump` and warn.)
- The unused `RELIABLE_MTIME_BACKENDS` constant was removed; ADR 0002's
  provider defaults live in the YAML `provider_defaults` section, as decided
  there, not in code.

## Alternatives considered

- Keep `--checksum` for crypt and accept the degradation: silent missed changes
  in a backup tool. Rejected.
- Hard-error on checksum-on-crypt: forbids a setting that rclone technically
  accepts, and overkill for a risk that only materialises on equal-size edits.
  Rejected.
- Detect crypt-over-unreliable-mtime at runtime: a new rclone call and test
  surface for a rare configuration. Deferred (documented instead).
