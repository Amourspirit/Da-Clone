"""Translate a .gitignore-style rules file into rclone exclusion patterns.

rclone has no native gitignore support, so this module performs the (lossy)
translation. Rules are translated **as exclusions** into rclone's
``exclude-from`` bare-pattern syntax.

Translation rules (gitignore -> rclone exclude pattern), applied
line-by-line; comments (``#``) and blank lines are skipped:

  - A trailing ``/`` marks a directory: ``foo/``        -> ``foo/**``
  - A leading ``/`` is root-anchored relative to the rules file's directory;
    since our rules file is scoped to its own subtree (see composer), the
    leading ``/`` is dropped and the pattern is emitted as-is.
  - ``.`` files and other bare names: ``build``         -> ``build/**`` (directory)
    and ``build`` (file) — emitted as ``build`` which, lacking a slash, matches
    a full path element at any depth (rclone semantics).
  - ``*``, ``**``, ``?``, ``[..]`` are kept verbatim (they already map well).
  - ``!`` negation is **not** supported: a negated line is skipped, because the
    tool's omission model is additive-only (no re-inclusion). A warning note is
    returned so the composer can surface it.
  - A pattern containing a ``/`` (other than a trailing one) is emitted with
    its leading ``/`` (if any) dropped; rclone matches it against the end of
    the path at any depth, which is the intended subtree-relative behavior.

The translation is intentionally conservative: when unsure, it emits a pattern
rather than dropping a rule (over-excluding is safer for a backup tool than
silently under-excluding).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List


@dataclass
class GitignoreResult:
    patterns: List[str] = field(default_factory=list)
    skipped_negations: List[str] = field(default_factory=list)
    comments_and_blanks: int = 0


def translate_line(line: str) -> "tuple[str | None, bool]":
    """Translate a single non-comment, non-blank gitignore line.

    Returns ``(pattern, negated)``; ``pattern`` is ``None`` if the line is not
    representable (and the caller should record it as unsupported).
    """
    raw = line.strip()
    negated = raw.startswith("!")
    if negated:
        body = raw[1:]
    else:
        body = raw
    body = body.strip()
    if not body:
        return (None, negated)

    # Strip inline comments (gitignore has no inline comments, but be defensive).
    if " #" in body:
        body = body.split(" #", 1)[0].rstrip()

    trailing_slash = body.endswith("/")
    if trailing_slash:
        body = body[:-1]

    # Drop a leading slash (subtree-relative scoping is handled by the composer
    # by anchoring these patterns under the rules file's directory).
    body = body.lstrip("/")

    if not body:
        return (None, negated)

    if trailing_slash:
        pattern = f"{body}/**"
    else:
        # A bare name matches that exact path element at any depth; a name with
        # a slash matches that relative path. Keep as-is (rclone slash rules do
        # the right thing for each).
        pattern = body

    return (pattern, negated)


def translate_file(text: str) -> GitignoreResult:
    """Translate the contents of a gitignore-style file into rclone patterns."""
    result = GitignoreResult()
    for line in text.splitlines():
        if not line.strip() or line.strip().startswith("#"):
            result.comments_and_blanks += 1
            continue
        pattern, negated = translate_line(line)
        if pattern is None:
            # Defensive: a line the translator can't map. Record as a supported
            # exclusion of nothing is wrong; instead skip and note it.
            continue
        if negated:
            result.skipped_negations.append(pattern)
            continue
        if pattern not in result.patterns:
            result.patterns.append(pattern)
    return result
