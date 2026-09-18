import pytest

from da_backup import config as cfgmod
from da_backup.schema import Config, ConfigError, Defaults, FolderConfig, SubfolderPolicy


def _cfg(defaults=None, folders=None, pdefaults=None):
    return Config(
        schema_version=1,
        defaults=defaults or Defaults(),
        folders=folders or [],
        provider_defaults=pdefaults or {},
    )


def test_effective_remote_folder_wins():
    d = Defaults(remote="gdrive:Def")
    f = FolderConfig(name="a", path="~/a", remote="proton:X")
    assert cfgmod.effective_remote(f, d) == "proton:X"


def test_effective_remote_defaults_fallback():
    d = Defaults(remote="gdrive:Def")
    f = FolderConfig(name="a", path="~/a")
    assert cfgmod.effective_remote(f, d) == "gdrive:Def"


def test_effective_remote_missing_raises():
    with pytest.raises(ConfigError):
        cfgmod.effective_remote(FolderConfig(name="a", path="~/a"), Defaults())


@pytest.mark.parametrize(
    "folder_checksum,default_checksum,prov_checksum,expected",
    [
        (True, None, None, True),      # folder wins
        (False, None, True, False),    # folder wins over provider
        (None, True, None, True),      # default wins
        (None, None, True, True),      # provider wins
        (None, None, False, False),
        (None, None, None, False),     # fallback
        (None, None, None, False),
    ],
)
def test_effective_checksum_priority(
    folder_checksum, default_checksum, prov_checksum, expected
):
    f = FolderConfig(name="a", path="~/a", checksum=folder_checksum)
    d = Defaults(checksum=default_checksum)
    pdefaults = {"drive": {"checksum": prov_checksum}}
    got = cfgmod.effective_checksum(f, d, "drive", pdefaults)
    assert got is expected


def test_effective_checksum_unknown_provider_type_falls_back():
    f = FolderConfig(name="a", path="~/a")  # checksum None
    d = Defaults()
    # provider type not in provider_defaults -> fallback False
    assert cfgmod.effective_checksum(f, d, "somesuch", {"drive": {"checksum": True}}) is False


def test_effective_exclude_additive():
    d = Defaults(exclude=["*.log"])
    f = FolderConfig(name="a", path="~/a", exclude=["*.pkl"])
    assert cfgmod.effective_exclude(f, d) == ["*.log", "*.pkl"]


def test_effective_sugar_or():
    d = Defaults(exclude_logs=True)
    f = FolderConfig(name="a", path="~/a", exclude_logs=False)
    sugar = cfgmod.effective_sugar(f, d)
    assert sugar["exclude_logs"] is True  # default OR'd True


def test_find_config_path_priority(monkeypatch, tmp_path):
    # env var wins over default
    cfgfile = tmp_path / "cfg.yaml"
    monkeypatch.setenv("BACKUP_CONFIG", str(cfgfile))
    assert cfgmod.find_config_path(None) == cfgfile
    # cli flag wins over env
    other = tmp_path / "other.yaml"
    assert cfgmod.find_config_path(str(other)) == other
    # default when neither
    monkeypatch.delenv("BACKUP_CONFIG", raising=False)
    assert cfgmod.find_config_path(None) == cfgmod.DEFAULT_CONFIG_PATH
