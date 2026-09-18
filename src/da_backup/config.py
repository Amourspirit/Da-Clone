"""Configuration loading: locate, read, and parse the YAML config file.

Separates *I/O* (finding the file on disk, reading YAML) from *validation*
(schema.py). The loader returns a :class:`~da_backup.schema.Config` and the
resolved effective per-folder settings (defaults merged in).
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import List

import yaml

from .schema import Config, Defaults, FolderConfig, SubfolderPolicy, ConfigError

DEFAULT_CONFIG_DIR = Path.home() / ".config" / "backup"
DEFAULT_CONFIG_PATH = DEFAULT_CONFIG_DIR / "config.yaml"
ENV_CONFIG_VAR = "BACKUP_CONFIG"
LOCK_FILENAME = ".backup.lock"


def find_config_path(cli_path: str | None = None) -> Path:
    """Resolve the config path from CLI flag, env var, or the default location.

    Order: explicit --config path > $BACKUP_CONFIG > ~/.config/backup/config.yaml
    """
    if cli_path:
        return Path(cli_path).expanduser()
    env_val = os.environ.get(ENV_CONFIG_VAR)
    if env_val:
        return Path(env_val).expanduser()
    return DEFAULT_CONFIG_PATH


def load_config(cli_path: str | None = None, lenient: bool = False) -> Config:
    """Locate, read, and parse the YAML config file into a ``Config``.

    Raises :class:`ConfigError` on a missing/unreadable file or validation error.
    """
    path = find_config_path(cli_path)
    if not path.is_file():
        raise ConfigError(f"config file not found: {path}")
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as e:
        raise ConfigError(f"cannot read config file {path}: {e}") from e
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise ConfigError(f"YAML parse error in {path}: {e}") from e
    if data is None:
        raise ConfigError(f"config file {path} is empty")
    from .schema import parse_config

    return parse_config(data, strict=not lenient)


def default_lock_path() -> Path:
    """Where the cross-process lockfile lives (next to the config dir default)."""
    return DEFAULT_CONFIG_DIR / LOCK_FILENAME


def effective_remote(folder: FolderConfig, defaults: Defaults) -> str:
    """Folder remote, falling back to the default remote."""
    if folder.remote:
        return folder.remote
    if defaults.remote:
        return defaults.remote
    raise ConfigError(
        f"folder '{folder.name}': no remote configured (set folder.remote or defaults.remote)"
    )


def effective_checksum(
    folder: FolderConfig, defaults: Defaults, provider_type: str, provider_defaults: dict
) -> bool:
    """Resolve the effective checksum flag for a folder.

    Priority (highest wins):
      1. folder.checksum (explicit per-folder override)
      2. defaults.checksum (explicit in the defaults block)
      3. provider_defaults[type].checksum (provider-derived default)
      4. False (reliable-mtime providers)
    """
    if folder.checksum is not None:
        return folder.checksum
    if defaults.checksum is not None:
        return defaults.checksum
    prov = provider_defaults.get(provider_type, {}).get("checksum")
    if prov is not None:
        return prov
    return False


def effective_exclude(
    folder: FolderConfig, defaults: Defaults
) -> List[str]:
    """Combine the defaults exclude list with the folder exclude list (additive)."""
    return list(defaults.exclude) + list(folder.exclude)


def effective_subfolder(folder: FolderConfig, defaults: Defaults) -> SubfolderPolicy:
    """Subfolder policy: folder's if given, else defaults'.

    (The loader always yields a SubfolderPolicy on both, defaulting to the
    standard marker/rules names, so this simply returns the folder's.)
    """
    return folder.subfolder


def effective_sugar(
    folder: FolderConfig, defaults: Defaults
) -> dict:
    """Combine boolean sugar keys (folders OR defaults; both additive)."""
    return {
        "exclude_logs": defaults.exclude_logs or folder.exclude_logs,
        "exclude_temp": defaults.exclude_temp or folder.exclude_temp,
        "exclude_node_modules": defaults.exclude_node_modules or folder.exclude_node_modules,
        "exclude_venv": defaults.exclude_venv or folder.exclude_venv,
    }
