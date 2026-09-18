import pytest

from da_backup.schema import ConfigError, parse_config, SUPPORTED_SCHEMA_VERSION


def _doc(**over):
    base = {
        "schema_version": SUPPORTED_SCHEMA_VERSION,
        "defaults": {"remote": "gdrive:Data"},
        "folders": [
            {"name": "a", "path": "~/a"},
            {"name": "b", "path": "~/b", "remote": "proton:X", "checksum": True},
        ],
    }
    base.update(over)
    return base


def test_parse_minimal():
    cfg = parse_config(_doc())
    assert cfg.schema_version == 1
    assert cfg.defaults.remote == "gdrive:Data"
    assert [f.name for f in cfg.folders] == ["a", "b"]
    # folder a inherits defaults; folder b overrides
    assert cfg.folders[0].remote is None
    assert cfg.folders[0].checksum is None
    assert cfg.folders[1].remote == "proton:X"
    assert cfg.folders[1].checksum is True


def test_schema_version_required():
    d = _doc()
    del d["schema_version"]
    with pytest.raises(ConfigError):
        parse_config(d)


def test_schema_version_must_match():
    with pytest.raises(ConfigError):
        parse_config(_doc(schema_version=99))


def test_unknown_top_key_rejected_strict():
    with pytest.raises(ConfigError):
        parse_config(_doc(bogus=1))


def test_unknown_folder_key_rejected_strict():
    d = _doc(folders=[{"name": "a", "path": "~/a", "bogus_key": 1}])
    with pytest.raises(ConfigError):
        parse_config(d)


def test_unknown_key_tolerated_lenient():
    d = _doc(folders=[{"name": "a", "path": "~/a", "bogus_key": 1}])
    cfg = parse_config(d, strict=False)
    assert cfg.folders[0].name == "a"


def test_top_level_must_be_mapping():
    with pytest.raises(ConfigError):
        parse_config(["not", "a", "mapping"])


def test_folders_required():
    with pytest.raises(ConfigError):
        parse_config({"schema_version": 1, "defaults": {"remote": "g"}})


def test_folder_requires_name_and_path():
    d = _doc(folders=[{"name": "a"}])  # missing path
    with pytest.raises(ConfigError):
        parse_config(d)


def test_bad_type_rejected():
    d = _doc(folders=[{"name": "a", "path": 5}])
    with pytest.raises(ConfigError):
        parse_config(d)


def test_provider_defaults_parsed():
    d = _doc(
        provider_defaults={"protondrive": {"checksum": True}, "drive": {"checksum": False}}
    )
    cfg = parse_config(d)
    assert cfg.provider_defaults["protondrive"]["checksum"] is True
    assert cfg.provider_defaults["drive"]["checksum"] is False


def test_subfolder_policy_defaults_and_null():
    d = _doc(folders=[{"name": "a", "path": "~/a"}])
    cfg = parse_config(d)
    assert cfg.folders[0].subfolder.marker == ".rclone_exclude"
    assert cfg.folders[0].subfolder.rules == ".backupignore"

    d2 = _doc(folders=[{"name": "a", "path": "~/a", "subfolder": {"marker": None}}])
    cfg2 = parse_config(d2)
    assert cfg2.folders[0].subfolder.marker is None
    assert cfg2.folders[0].subfolder.rules == ".backupignore"


def test_sugar_keys_and_exclude_list():
    d = _doc(
        folders=[
            {
                "name": "a",
                "path": "~/a",
                "exclude": ["*.pkl"],
                "exclude_logs": True,
                "exclude_venv": True,
            }
        ]
    )
    cfg = parse_config(d)
    f = cfg.folders[0]
    assert f.exclude == ["*.pkl"]
    assert f.exclude_logs is True
    assert f.exclude_venv is True
