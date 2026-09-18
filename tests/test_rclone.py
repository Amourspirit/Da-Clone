import json

from da_backup.rclone import Rclone, RcloneError, VersionInfo


def _mk(tmp, name, body):
    p = tmp / name
    p.write_text(body)
    return str(p)


def test_version_parse(tmp_path):
    script = _mk(
        tmp_path,
        "rclone",
        "#!/bin/sh\n"
        'if [ "$1" = "version" ]; then echo rclone v1.75.1; exit 0; fi\n'
        'out=""; for a in "$@"; do out="$out $a"; done\n'
        'echo "ran:$out"\n',
    )
    if sys_platform := __import__("sys").platform:
        pass
    import os

    import os

    os.chmod(script, 0o755)
    rc = Rclone(binary=script)
    v = rc.version()
    assert v.major == 1 and v.minor == 75
    assert v.meets_minimum((1, 64))
    assert not v.meets_minimum((2, 0))


def test_version_too_old(tmp_path):
    script = _mk(
        tmp_path,
        "rclone",
        "#!/bin/sh\nif [ \"$1\" = \"version\" ]; then echo rclone v1.10.0; exit 0; fi\n",
    )
    import os

    os.chmod(script, 0o755)
    rc = Rclone(binary=script)
    try:
        rc.check_version()
        assert False, "expected RcloneError"
    except RcloneError as e:
        assert "too old" in str(e)


def test_list_remotes_json(tmp_path):
    payload = json.dumps(
        [
            {"Name": "gdrive", "Type": "drive"},
            {"Name": "proton", "Type": "protondrive"},
        ]
    )
    script = _mk(
        tmp_path,
        "rclone",
        "#!/bin/sh\n"
        'if [ "$1" = "listremotes" ]; then cat <<EOF\n'
        + payload + "\nEOF\nexit 0; fi\n",
    )
    import os

    os.chmod(script, 0o755)
    rc = Rclone(binary=script)
    remotes = rc.list_remotes()
    assert remotes["gdrive"]["type"] == "drive"
    assert remotes["proton"]["type"] == "protondrive"
    assert rc.remote_exists("gdrive:Data") is True
    assert rc.remote_exists("nope:X") is False
    assert rc.remote_type("proton:X") == "protondrive"


def test_copy_builds_args(tmp_path):
    captured = tmp_path / "args.txt"
    script = _mk(
        tmp_path,
        "rclone",
        "#!/bin/sh\nprintf '%s\\n' \"$@\" > " + str(captured) + "\necho ok\n",
    )
    import os

    os.chmod(script, 0o755)
    rc = Rclone(binary=script)
    excl = tmp_path / "excl.txt"
    excl.write_text("*.log\n")
    rc.copy(
        "/src",
        "gdrive:Data",
        checksum=True,
        dry_run=True,
        exclude_from_path=excl,
        exclude_if_present=[".rclone_exclude"],
    )
    args = [l for l in captured.read_text().splitlines() if l.strip()]
    assert args[0] == "copy"
    assert args[1] == "/src"
    assert args[2] == "gdrive:Data"
    assert "--checksum" in args
    assert "--dry-run" in args
    assert "--exclude-from" in args and str(excl) in args
    assert "--exclude-if-present" in args and ".rclone_exclude" in args


def test_binary_missing_raises(tmp_path):
    rc = Rclone(binary=str(tmp_path / "does_not_exist_rclone"))
    try:
        rc.version()
        assert False, "expected RcloneError"
    except RcloneError as e:
        assert "not found" in str(e)
