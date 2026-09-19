import yaml

from da_backup.runner import Validator
from da_backup.schema import parse_config


class FakeRclone:
    """Stub with just the two methods Validator uses."""

    def check_version(self, minimum=None):
        return type("V", (), {"major": 1, "minor": 75})()

    def list_remotes(self):
        return {"gcrypt": {"type": "crypt"}, "gdrive": {"type": "drive"}}


def _cfg(tmp_path, remote, checksum=None):
    lines = [
        "schema_version: 1",
        "defaults:",
        f"  remote: {remote}",
    ]
    if checksum is not None:
        lines.append(f"  checksum: {str(checksum).lower()}")
    lines += [
        "folders:",
        "  - name: enc",
        f"    path: {tmp_path}",
    ]
    return parse_config(yaml.safe_load("\n".join(lines)))


def _crypt_warns(result):
    return [i for i in result.issues if i.severity == "warn" and "crypt" in i.message]


def test_validate_warns_checksum_on_crypt(tmp_path):
    result = Validator(FakeRclone()).validate(_cfg(tmp_path, "gcrypt:Data", checksum=True))
    warns = _crypt_warns(result)
    assert len(warns) == 1
    assert "gcrypt:Data" in warns[0].message
    assert result.ok  # warning, not error


def test_validate_silent_crypt_default_checksum(tmp_path):
    result = Validator(FakeRclone()).validate(_cfg(tmp_path, "gcrypt:Data"))
    assert _crypt_warns(result) == []


def test_validate_silent_checksum_on_drive(tmp_path):
    result = Validator(FakeRclone()).validate(_cfg(tmp_path, "gdrive:Data", checksum=True))
    assert _crypt_warns(result) == []
