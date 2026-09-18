"""Configuration schema definitions and validation.

The schema is versioned. The loader parses a YAML document and raises
:class:`ConfigError` on any problem so the tool fails loudly rather than
guessing. Unknown keys are rejected by default (strict); the CLI may pass
``lenient=True`` to tolerate them.

This module holds the *data model* of the config only — it is pure data plus
validation, no filesystem or rclone I/O.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional

# The only schema version this build understands. Bump deliberately and add a
# migration in config.py when the shape changes.
SUPPORTED_SCHEMA_VERSION = 1


class ConfigError(Exception):
    """Raised for any configuration problem (bad version, unknown key, bad type, ...)."""


def _fail(path: str, message: str, errors: List[str]) -> None:
    errors.append(f"{path}: {message}")


def _expect_type(value, expected, path: str, errors: List[str]) -> None:
    if expected is None:
        return
    if isinstance(expected, tuple):
        if not isinstance(value, expected):
            _fail(path, f"expected one of {expected}, got {type(value).__name__}", errors)
    elif not isinstance(value, expected):
        _fail(path, f"expected {expected.__name__}, got {type(value).__name__}", errors)


def _check_known_keys(d: dict, allowed, path: str, strict: bool, errors: List[str]) -> None:
    if not strict:
        return
    unknown = set(d.keys()) - set(allowed)
    if unknown:
        _fail(path, f"unknown key(s): {sorted(unknown)}", errors)


def _as_str(value, path: str, errors: List[str]) -> Optional[str]:
    if value is None:
        return None
    _expect_type(value, str, path, errors)
    if isinstance(value, str):
        return value
    return None


def _as_nullable_str(value, path: str, errors: List[str]) -> Optional[str]:
    """A string key that may be absent/None. Returns the string or None."""
    if value is None:
        return None
    _expect_type(value, str, path, errors)
    return value if isinstance(value, str) else None


def _as_bool(value, path: str, errors: List[str], *, nullable=False):
    if value is None:
        if nullable:
            return None
        _fail(path, "value required (true/false)", errors)
        return None
    if isinstance(value, bool):
        return value
    _fail(path, "expected true or false", errors)
    return None


def _as_str_list(value, path: str, errors: List[str]) -> List[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        _fail(path, "expected a list", errors)
        return []
    for i, item in enumerate(value):
        _expect_type(item, str, f"{path}[{i}]", errors)
    return [v for v in value if isinstance(v, str)]


@dataclass
class SubfolderPolicy:
    """Per-folder subfolder-omission policy.

    ``marker`` is a filename whose *presence* skips the whole subfolder.
    ``rules`` is a gitignore-style filename whose *contents* are honoured.
    Either may be ``None`` (disabled) or a filename string.
    """

    marker: Optional[str] = ".rclone_exclude"
    rules: Optional[str] = ".backupignore"

    @classmethod
    def parse(cls, value, path: str, strict: bool, errors: List[str]) -> "SubfolderPolicy":
        path = path or "subfolder"
        if value is None:
            return cls()  # inherit defaults
        _expect_type(value, dict, path, errors)
        if not isinstance(value, dict):
            return cls()
        _check_known_keys(value, ("marker", "rules"), path, strict, errors)
        marker = _parse_optional_str(value.get("marker", cls.marker), f"{path}.marker", errors)
        rules = _parse_optional_str(value.get("rules", cls.rules), f"{path}.rules", errors)
        return cls(marker=marker, rules=rules)


def _parse_optional_str(value, path: str, errors: List[str]) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, str):
        return value
    _fail(path, "expected a filename string or null", errors)
    return None


@dataclass
class FolderConfig:
    """Configuration for a single backup folder."""

    name: str
    path: str
    enabled: bool = True
    remote: Optional[str] = None
    checksum: Optional[bool] = None
    exclude: List[str] = field(default_factory=list)
    exclude_logs: bool = False
    exclude_temp: bool = False
    exclude_node_modules: bool = False
    exclude_venv: bool = False
    subfolder: SubfolderPolicy = field(default_factory=SubfolderPolicy)


_ALLOWED_FOLDER = (
    "name",
    "path",
    "enabled",
    "remote",
    "checksum",
    "exclude",
    "exclude_logs",
    "exclude_temp",
    "exclude_node_modules",
    "exclude_venv",
    "subfolder",
)


def _parse_folder(value, index: int, strict: bool, errors: List[str]) -> Optional[FolderConfig]:
    path = f"folders[{index}]"
    _expect_type(value, dict, path, errors)
    if not isinstance(value, dict):
        return None
    _check_known_keys(value, _ALLOWED_FOLDER, path, strict, errors)

    name = _as_str(value.get("name"), f"{path}.name", errors)
    folder_path = _as_str(value.get("path"), f"{path}.path", errors)
    if name is None:
        _fail(f"{path}.name", "required", errors)
    if folder_path is None:
        _fail(f"{path}.path", "required", errors)

    enabled = _as_bool(value.get("enabled", True), f"{path}.enabled", errors)
    remote = _as_nullable_str(value.get("remote"), f"{path}.remote", errors)
    checksum = _as_bool(value.get("checksum"), f"{path}.checksum", errors, nullable=True)

    exclude = _as_str_list(value.get("exclude", []), f"{path}.exclude", errors)
    exclude_logs = _as_bool(value.get("exclude_logs", False), f"{path}.exclude_logs", errors)
    exclude_temp = _as_bool(value.get("exclude_temp", False), f"{path}.exclude_temp", errors)
    exclude_node_modules = _as_bool(
        value.get("exclude_node_modules", False), f"{path}.exclude_node_modules", errors
    )
    exclude_venv = _as_bool(value.get("exclude_venv", False), f"{path}.exclude_venv", errors)
    subfolder = SubfolderPolicy.parse(value.get("subfolder"), f"{path}.subfolder", strict, errors)

    if name is None or folder_path is None:
        return None
    return FolderConfig(
        name=name,
        path=folder_path,
        enabled=bool(enabled),
        remote=remote,
        checksum=checksum,
        exclude=exclude,
        exclude_logs=bool(exclude_logs),
        exclude_temp=bool(exclude_temp),
        exclude_node_modules=bool(exclude_node_modules),
        exclude_venv=bool(exclude_venv),
        subfolder=subfolder,
    )


_ALLOWED_DEFAULTS = (
    "remote",
    "checksum",
    "exclude",
    "exclude_logs",
    "exclude_temp",
    "exclude_node_modules",
    "exclude_venv",
    "subfolder",
)


@dataclass
class Defaults:
    remote: Optional[str] = None
    checksum: Optional[bool] = None
    exclude: List[str] = field(default_factory=list)
    exclude_logs: bool = False
    exclude_temp: bool = False
    exclude_node_modules: bool = False
    exclude_venv: bool = False
    subfolder: SubfolderPolicy = field(default_factory=SubfolderPolicy)

    @classmethod
    def parse(cls, value, strict: bool, errors: List[str]) -> "Defaults":
        path = "defaults"
        if value is None:
            return cls()
        _expect_type(value, dict, path, errors)
        if not isinstance(value, dict):
            return cls()
        _check_known_keys(value, _ALLOWED_DEFAULTS, path, strict, errors)
        remote = _as_nullable_str(value.get("remote"), f"{path}.remote", errors)
        checksum = _as_bool(value.get("checksum"), f"{path}.checksum", errors, nullable=True)
        exclude = _as_str_list(value.get("exclude", []), f"{path}.exclude", errors)
        exclude_logs = _as_bool(value.get("exclude_logs", False), f"{path}.exclude_logs", errors)
        exclude_temp = _as_bool(value.get("exclude_temp", False), f"{path}.exclude_temp", errors)
        exclude_node_modules = _as_bool(
            value.get("exclude_node_modules", False), f"{path}.exclude_node_modules", errors
        )
        exclude_venv = _as_bool(value.get("exclude_venv", False), f"{path}.exclude_venv", errors)
        subfolder = SubfolderPolicy.parse(value.get("subfolder"), f"{path}.subfolder", strict, errors)
        return cls(
            remote=remote,
            checksum=checksum,
            exclude=exclude,
            exclude_logs=bool(exclude_logs),
            exclude_temp=bool(exclude_temp),
            exclude_node_modules=bool(exclude_node_modules),
            exclude_venv=bool(exclude_venv),
            subfolder=subfolder,
        )


def _parse_provider_defaults(value, strict: bool, errors: List[str]) -> dict:
    """Parse the optional provider_defaults section into {type: {checksum: bool}}.

    ``type`` is the rclone backend name (e.g. ``drive``, ``protondrive``).
    Only ``checksum`` is modelled per provider for now; other keys are
    rejected in strict mode.
    """
    result: dict = {}
    path = "provider_defaults"
    if value is None:
        return result
    _expect_type(value, dict, path, errors)
    if not isinstance(value, dict):
        return result
    for rtype, opts in value.items():
        p = f"{path}.{rtype}"
        _expect_type(opts, dict, p, errors)
        if not isinstance(opts, dict):
            continue
        _check_known_keys(opts, ("checksum",), p, strict, errors)
        checksum = _as_bool(opts.get("checksum", False), f"{p}.checksum", errors, nullable=True)
        result[str(rtype)] = {"checksum": checksum}
    return result


_ALLOWED_TOP = ("schema_version", "defaults", "provider_defaults", "folders")


@dataclass
class Config:
    schema_version: int
    defaults: Defaults
    folders: List[FolderConfig]
    provider_defaults: dict = field(default_factory=dict)


def parse_config(data, strict: bool = True) -> Config:
    """Parse a decoded YAML mapping into a :class:`Config`, raising on error.

    ``strict`` False tolerates unknown keys (the --lenient path).
    """
    errors: List[str] = []
    if not isinstance(data, dict):
        raise ConfigError("top level: config must be a mapping")

    _check_known_keys(data, _ALLOWED_TOP, "top", strict, errors)

    # schema_version (required, must equal supported)
    if "schema_version" not in data:
        errors.append("schema_version: required")
        sv = None
    else:
        sv = data["schema_version"]
        _expect_type(sv, int, "schema_version", errors)
        if isinstance(sv, int) and sv != SUPPORTED_SCHEMA_VERSION:
            errors.append(
                f"schema_version: unsupported value {sv} (this build supports {SUPPORTED_SCHEMA_VERSION})"
            )

    defaults = Defaults.parse(data.get("defaults"), strict, errors)
    provider_defaults = _parse_provider_defaults(data.get("provider_defaults"), strict, errors)

    folders = []
    raw_folders = data.get("folders")
    if raw_folders is None:
        errors.append("folders: required (may be an empty list)")
    else:
        _expect_type(raw_folders, list, "folders", errors)
        if isinstance(raw_folders, list):
            for i, item in enumerate(raw_folders):
                folder = _parse_folder(item, i, strict, errors)
                if folder is not None:
                    folders.append(folder)

    if errors:
        raise ConfigError("config errors:\n  " + "\n  ".join(errors))

    return Config(
        schema_version=SUPPORTED_SCHEMA_VERSION,
        defaults=defaults,
        folders=folders,
        provider_defaults=provider_defaults,
    )
