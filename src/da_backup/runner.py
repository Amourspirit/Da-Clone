"""Orchestrates a backup run and the validate pre-flight.

Separates the *policy* (which folders, to which remote, with what options)
from the *rclone mechanics* (rclone.py). :class:`Runner` produces a
:class:`RunReport` describing each folder's outcome; it never writes config,
only invokes rclone and records results.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

from .config import (
    effective_checksum,
    effective_remote,
    effective_subfolder,
)
from .exclusions import ExclusionWriter, build_plan
from .rclone import Rclone, RcloneError, MIN_RCLONE_VERSION
from .schema import Config, FolderConfig


@dataclass
class FolderOutcome:
    name: str
    path: str
    remote: str
    enabled: bool = True
    skipped_reason: Optional[str] = None
    returncode: Optional[int] = None
    checksum: bool = False
    uploaded: str = ""
    errors: str = ""
    dry_run: bool = False


@dataclass
class RunReport:
    folder_outcomes: List[FolderOutcome] = field(default_factory=list)
    rclone_version: str = ""

    @property
    def failed(self) -> int:
        return sum(1 for o in self.folder_outcomes if o.returncode not in (0, None) or (o.skipped_reason and o.enabled))

    @property
    def all_failed_or_ok(self) -> bool:
        for o in self.folder_outcomes:
            if not o.enabled:
                continue
            if o.returncode is not None and o.returncode != 0:
                return False
        return True


class Runner:
    def __init__(self, rclone: Rclone, log_dir: Optional[Path] = None):
        self.rclone = rclone
        self.log_dir = log_dir

    def _resolve_root(self, folder: FolderConfig) -> "Optional[Path]":
        p = Path(os.path.expanduser(folder.path))
        if p.is_absolute():
            return p
        return Path.cwd() / p

    def run_folder(self, folder: FolderConfig, cfg: Config, *, dry_run: bool = False) -> FolderOutcome:
        root = self._resolve_root(folder)
        outcome = FolderOutcome(
            name=folder.name,
            path=str(folder.path),
            remote=effective_remote(folder, cfg.defaults),
            enabled=folder.enabled,
            dry_run=dry_run,
        )

        if not folder.enabled:
            outcome.skipped_reason = "disabled"
            return outcome

        if root is None or not root.is_dir():
            outcome.skipped_reason = f"local path missing: {root}"
            outcome.returncode = 1
            return outcome

        try:
            exists = self.rclone.remote_exists(outcome.remote)
        except RcloneError as e:
            outcome.skipped_reason = f"could not verify remote: {e}"
            outcome.returncode = 1
            return outcome
        if not exists:
            outcome.skipped_reason = (
                f"remote '{outcome.remote}' not found in rclone config "
                f"(create it with: rclone config create {outcome.remote.split(':',1)[0]} <type>)"
            )
            outcome.returncode = 1
            return outcome

        provider_type = self.rclone.remote_type(outcome.remote)
        checksum = effective_checksum(folder, cfg.defaults, provider_type, cfg.provider_defaults)
        outcome.checksum = checksum

        plan = build_plan(folder, cfg.defaults, root)
        writer = ExclusionWriter()
        try:
            exclude_from = writer.write(plan, folder.name) if plan.exclude_patterns else None
            result = self.rclone.copy(
                str(root),
                outcome.remote,
                checksum=checksum,
                dry_run=dry_run,
                exclude_from_path=exclude_from,
                exclude_if_present=plan.exclude_if_present,
            )
        finally:
            writer.cleanup()

        outcome.returncode = result.returncode
        if result.returncode == 0:
            outcome.uploaded = _summarize_stats(result.output)
        else:
            outcome.errors = result.output.strip()[-4000:]
        return outcome

    def run(self, cfg: Config, *, dry_run: bool = False, only: "Optional[str]" = None) -> RunReport:
        report = RunReport()
        try:
            report.rclone_version = _version_str(self.rclone.version())
        except RcloneError:
            pass
        for folder in cfg.folders:
            if only is not None and folder.name != only:
                continue
            report.folder_outcomes.append(self.run_folder(folder, cfg, dry_run=dry_run))
        return report


@dataclass
class ValidationIssue:
    severity: str  # "error" | "warn"
    message: str


@dataclass
class ValidationResult:
    ok: bool
    issues: List[ValidationIssue]
    remote_types: "dict[str, str]" = field(default_factory=dict)
    rclone_version: str = ""


def _version_str(v) -> str:
    return f"{v.major}.{v.minor}"


def _summarize_stats(output: str) -> str:
    """Pull rclone's final 'Transferred: ...' line if present."""
    for line in reversed(output.splitlines()):
        if line.startswith("Transferred:"):
            return line.strip()
    return ""


class Validator:
    """Pre-flight checks: schema already parsed; we verify paths + remotes."""

    def __init__(self, rclone: Rclone, minimum=MIN_RCLONE_VERSION):
        self.rclone = rclone
        self.minimum = minimum

    def validate(self, cfg: Config) -> ValidationResult:
        issues: List[ValidationIssue] = []
        ok = True
        remote_types: dict = {}
        rclone_version = ""

        # 1. rclone present + version gate.
        try:
            v = self.rclone.check_version(self.minimum)
            rclone_version = f"{v.major}.{v.minor}"
        except RcloneError as e:
            issues.append(ValidationIssue("error", str(e)))
            ok = False
            rclone_version = "(unavailable)"

        # 2. Local paths exist.
        for folder in cfg.folders:
            if not folder.enabled:
                continue
            root = Path(os.path.expanduser(folder.path))
            if not root.is_dir():
                issues.append(ValidationIssue(
                    "error", f"folder '{folder.name}': local path missing: {root}"
                ))
                ok = False

        # 3. Remotes exist + record their type.
        try:
            remotes = self.rclone.list_remotes()
        except RcloneError as e:
            issues.append(ValidationIssue("error", f"could not list remotes: {e}"))
            ok = False
            remotes = {}

        for folder in cfg.folders:
            if not folder.enabled:
                continue
            remote = effective_remote(folder, cfg.defaults)
            name = remote.split(":", 1)[0]
            if name in remotes:
                rtype = remotes[name].get("type", "")
                remote_types[folder.name] = rtype
                if rtype == "crypt" and effective_checksum(
                    folder, cfg.defaults, rtype, cfg.provider_defaults
                ):
                    issues.append(ValidationIssue(
                        "warn",
                        f"folder '{folder.name}': remote '{remote}' is a crypt remote; rclone "
                        "stores no hashes for crypt, so --checksum degrades to size-only "
                        "comparison and can silently skip changed files. Set checksum: false "
                        "(see ADR 0004).",
                    ))
            else:
                issues.append(ValidationIssue(
                    "error",
                    f"folder '{folder.name}': remote '{remote}' not found in rclone config "
                    f"(create with: rclone config create {name} <type>)",
                ))
                ok = False

        # 4. No folders at all -> warn.
        if not cfg.folders:
            issues.append(ValidationIssue("warn", "no folders configured"))

        return ValidationResult(ok=ok, issues=issues, remote_types=remote_types, rclone_version=rclone_version)
