"""Command-line interface for da-backup.

Subcommands:
  run       Run all enabled folders (or --folder NAME) via rclone copy.
  validate  Pre-flight: rclone version, local paths, remotes, derived defaults.
  version   Show tool and rclone versions.

Global flags: --config PATH, --lenient, -v/--verbose.
Exit codes: 0 = all good; 1 = one or more errors (failed folder, validation
failure, or config error); 2 = usage/config error.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import os
import sys
from pathlib import Path
from typing import List, Optional

from . import __version__
from .config import (
    ConfigError,
    default_lock_path,
    effective_checksum,
    effective_remote,
    load_config,
)
from .rclone import MIN_RCLONE_VERSION, Rclone, RcloneError
from .runner import Runner, ValidationIssue, Validator


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="backup",
        description="One-way local->cloud backup of project data via rclone.",
    )
    p.add_argument("--config", help="Path to the YAML config file (default ~/.config/backup/config.yaml, or $BACKUP_CONFIG).")
    p.add_argument("--lenient", action="store_true", help="Tolerate unknown keys in the config.")
    p.add_argument("-v", "--verbose", action="store_true", help="Verbosely print rclone output.")
    sub = p.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="Run enabled folders.")
    run.add_argument("--folder", help="Run only this folder (by name).")
    run.add_argument("--dry-run", action="store_true", help="Preview without transferring.")

    sub.add_parser("validate", help="Pre-flight checks (no transfer).")
    sub.add_parser("version", help="Show tool and rclone versions.")
    return p


def _log_dir(config_path: Path) -> Path:
    # Logs live alongside the resolved config file's directory.
    return config_path.parent / "logs"


def _acquire_lock(lock_path: Path) -> "Optional[Path]":
    """Create the lockfile; return its path if acquired, None if another holds it."""
    pid = os.getpid()
    try:
        with open(lock_path, "w") as f:
            existing = None
            f.write(f"{pid}\n")
    except OSError:
        pass
    # Simple staleness check: if the pid in the lock isn't alive, steal it.
    try:
        content = lock_path.read_text().strip()
        lock_pid = int(content.splitlines()[0]) if content else None
        if lock_pid is not None and lock_pid != pid:
            try:
                os.kill(lock_pid, 0)  # raises if not alive
                return None  # someone else alive holds it
            except (OSError, ProcessLookupError):
                # Stale lock; we already wrote our pid, proceed.
                pass
    except OSError:
        pass
    return lock_path


def _release_lock(lock_path: "Optional[Path]") -> None:
    if lock_path is None:
        return
    try:
        if lock_path.exists() and str(os.getpid()) in lock_path.read_text():
            lock_path.unlink()
    except OSError:
        pass


def cmd_version(args) -> int:
    print(f"da-backup {__version__}")
    rclone = Rclone()
    try:
        v = rclone.version()
        note = "ok" if v.meets_minimum(MIN_RCLONE_VERSION) else "TOO OLD"
        print(f"rclone {v.major}.{v.minor} (minimum {MIN_RCLONE_VERSION[0]}.{MIN_RCLONE_VERSION[1]}, {note})")
    except RcloneError as e:
        print(f"rclone not available: {e}")
        return 2
    return 0


def cmd_validate(args) -> int:
    config_path = _config_path(args)
    try:
        cfg = load_config(str(config_path) if config_path else None, lenient=args.lenient)
    except ConfigError as e:
        print(f"config error:\n{e}", file=sys.stderr)
        return 1

    rclone = Rclone()
    validator = Validator(rclone, MIN_RCLONE_VERSION)
    result = validator.validate(cfg)

    print(f"validating config: {config_path}")
    print(f"rclone: {result.rclone_version or '(unavailable)'}")
    print()

    if not result.issues:
        print("OK: no problems found.")
    else:
        for issue in result.issues:
            tag = "ERROR" if issue.severity == "error" else "warn"
            print(f"  [{tag}] {issue.message}")
    print()

    # Show derived defaults per folder.
    enabled = [f for f in cfg.folders if f.enabled]
    if enabled:
        print("folders:")
        for f in enabled:
            try:
                remote = effective_remote(f, cfg.defaults)
            except ConfigError as e:
                print(f"  - {f.name}: <no remote: {e}>")
                continue
            rtype = result.remote_types.get(f.name, "?")
            checksum = effective_checksum(f, cfg.defaults, rtype, cfg.provider_defaults)
            print(f"  - {f.name}: remote={remote} (type={rtype}) checksum={checksum} path={f.path}")

    return 0 if result.ok else 1


def cmd_run(args) -> int:
    config_path = _config_path(args)
    try:
        cfg = load_config(str(config_path) if config_path else None, lenient=args.lenient)
    except ConfigError as e:
        print(f"config error:\n{e}", file=sys.stderr)
        return 1

    # Version gate before doing any transfers.
    rclone = Rclone()
    try:
        rclone.check_version(MIN_RCLONE_VERSION)
    except RcloneError as e:
        print(f"aborting: {e}", file=sys.stderr)
        return 1

    lock_path = _acquire_lock(default_lock_path())
    if lock_path is None:
        print("another backup run is in progress (lock held); aborting.", file=sys.stderr)
        return 1

    runner = Runner(rclone, log_dir=_log_dir(config_path))
    try:
        report = runner.run(cfg, dry_run=args.dry_run, only=args.folder)
    finally:
        _release_lock(lock_path)

    mode = "dry-run" if args.dry_run else "run"
    print(f"backup {mode} — {len(report.folder_outcomes)} folder(s)")
    print()
    any_failed = False
    for o in report.folder_outcomes:
        if not o.enabled:
            continue
        if o.skipped_reason:
            print(f"  [skip] {o.name}: {o.skipped_reason}")
            any_failed = True
        elif o.returncode == 0:
            line = f"  [ok]   {o.name} -> {o.remote}"
            if o.uploaded:
                line += f" ({o.uploaded})"
            print(line)
        else:
            any_failed = True
            print(f"  [FAIL] {o.name} -> {o.remote}")
            if args.verbose:
                print(o.errors)
    print()

    # Per-run log (append) + failure summary.
    _write_run_log(config_path, report, args.verbose)

    if any_failed:
        print("completed with errors (see above)", file=sys.stderr)
        return 1
    print("completed successfully.")
    return 0


def _config_path(args) -> "Optional[Path]":
    from .config import find_config_path

    return find_config_path(args.config)


def _write_run_log(config_path: Path, report, verbose: bool) -> None:
    try:
        log_dir = config_path.parent / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        day = _dt.date.today().isoformat()
        stamp = _dt.datetime.now().strftime("%H%M%S")
        log_path = log_dir / f"{day}-{stamp}.log"
        lines = [f"# da-backup run {stamp}", f"rclone {report.rclone_version}", ""]
        for o in report.folder_outcomes:
            status = "disabled" if not o.enabled else (
                "skip" if o.skipped_reason else ("ok" if o.returncode == 0 else "fail"))
            lines.append(f"[{status}] {o.name} -> {o.remote}")
            if o.skipped_reason:
                lines.append(f"    reason: {o.skipped_reason}")
            if verbose and o.errors:
                lines.append(o.errors)
        log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except OSError:
        pass  # logging is best-effort; never fail the run over it


def main(argv: "Optional[List[str]]" = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "version":
            return cmd_version(args)
        if args.command == "validate":
            return cmd_validate(args)
        if args.command == "run":
            return cmd_run(args)
        parser.error(f"unknown command {args.command}")
        return 2
    except RcloneError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    except ConfigError as e:
        print(f"config error:\n{e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
