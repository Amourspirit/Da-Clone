"""Thin, testable wrapper around the rclone binary.

All rclone interaction goes through :class:`Rclone` so tests can substitute a
fake. The wrapper runs rclone as a subprocess, captures combined output, and
returns a :class:`CommandResult`. It never shells out through ``sh`` — the
argument list is passed directly to avoid shell-injection via config values.
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

from . import __version__

# Minimum rclone version required (Proton Drive support landed at 1.64).
MIN_RCLONE_VERSION = (1, 64)

# Backend type names that have reliable cloud-side mtime (size+mtime comparison
# is correct). Any type NOT in this set is treated as unreliable-mtime, so the
# provider-derived default for checksum is True. (See ADR 0002.)
RELIABLE_MTIME_BACKENDS = {"drive", "s3", "b2", "onedrive", "azureblob", "google drive"}


@dataclass
class CommandResult:
    args: List[str]
    returncode: int
    output: str


@dataclass
class VersionInfo:
    raw: str
    major: int
    minor: int

    def meets_minimum(self, minimum=MIN_RCLONE_VERSION) -> bool:
        return (self.major, self.minor) >= minimum


class RcloneError(Exception):
    """Raised when the rclone binary cannot be found or a command errors."""


class Rclone:
    def __init__(self, binary: str = "rclone"):
        self.binary = binary

    # ---- version / preflight -------------------------------------------
    def version(self) -> VersionInfo:
        r = self._run(["version"])
        if r.returncode != 0:
            raise RcloneError(f"rclone version failed: {r.output}")
        m = re.search(r"rclone v(\d+)\.(\d+)", r.output)
        if not m:
            raise RcloneError(f"could not parse rclone version from: {r.output!r}")
        return VersionInfo(raw=r.output, major=int(m.group(1)), minor=int(m.group(2)))

    def check_version(self, minimum=MIN_RCLONE_VERSION) -> VersionInfo:
        v = self.version()
        if not v.meets_minimum(minimum):
            raise RcloneError(
                f"rclone {v.major}.{v.minor} is too old; da-backup requires >= "
                f"{minimum[0]}.{minimum[1]} (Proton Drive support). Upgrade rclone."
            )
        return v

    # ---- remotes -------------------------------------------------------
    def list_remotes(self) -> "dict[str, dict]":
        """Return {remote_name: {type: backend_type, ...}} via listremotes --json."""
        r = self._run(["listremotes", "--json"])
        if r.returncode != 0:
            out = r.output.strip()
            if "password" in out.lower() or "configuration password" in out.lower():
                raise RcloneError(
                    "the rclone config appears to be password-protected (interactive). "
                    "da-backup runs rclone non-interactively; unlock it once with "
                    "'rclone config' (enter the password) so the config file is cached, "
                    "or use 'rclone config encryption' to manage it."
                )
            raise RcloneError(f"rclone listremotes failed: {out}")
        import json

        try:
            data = json.loads(r.output)
        except json.JSONDecodeError as e:
            raise RcloneError(f"could not parse listremotes JSON: {e}\n{r.output}") from e
        out: dict = {}
        for item in data:
            name = item.get("Name") or item.get("name")
            if name:
                out[str(name)] = {
                    "type": item.get("Type") or item.get("type") or "",
                    "description": item.get("Description") or item.get("description") or "",
                }
        return out

    def remote_exists(self, remote_ref: str) -> "bool":
        """``remote_ref`` is like ``gdrive:ProjectData``; check the name part.

        Raises :class:`RcloneError` if the remote list cannot be read at all (e.g.
        the rclone config is password-protected / interactive), so callers can
        distinguish "listing unavailable" from "remote genuinely absent".
        """
        name = remote_ref.split(":", 1)[0]
        return name in self.list_remotes()

    def remote_type(self, remote_ref: str) -> "str":
        """Return the backend type for ``name:path`` (empty if unknown)."""
        name = remote_ref.split(":", 1)[0]
        info = self.list_remotes().get(name, {})
        return info.get("type", "")

    # ---- transfer ------------------------------------------------------
    def copy(
        self,
        src: str,
        dst: str,
        *,
        checksum: bool = False,
        dry_run: bool = False,
        exclude_from_path: "Optional[Path]" = None,
        exclude_if_present: "Optional[List[str]]" = None,
        extra: "Optional[List[str]]" = None,
    ) -> CommandResult:
        args = ["copy", src, dst]
        if checksum:
            args.append("--checksum")
        if dry_run:
            args.append("--dry-run")
        if exclude_from_path is not None:
            args += ["--exclude-from", str(exclude_from_path)]
        for marker in exclude_if_present or []:
            args += ["--exclude-if-present", marker]
        if extra:
            args += list(extra)
        return self._run(args)

    # ---- plumbing ------------------------------------------------------
    def _run(self, args: List[str]) -> CommandResult:
        full = [self.binary] + args
        try:
            proc = subprocess.run(
                full,
                capture_output=True,
                text=True,
                timeout=None,
                stdin=subprocess.DEVNULL,  # never let rclone block on an interactive prompt
            )
        except FileNotFoundError as e:
            raise RcloneError(
                f"rclone binary not found as {self.binary!r}. Install rclone and ensure "
                f"it is on PATH."
            ) from e
        except subprocess.TimeoutExpired as e:
            raise RcloneError(f"rclone timed out: {' '.join(full)}") from e
        combined = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
        return CommandResult(args=full, returncode=proc.returncode, output=combined)
