from da_backup.gitignore import translate_file, translate_line


def test_directory_trailing_slash():
    assert translate_line("foo/") == ("foo/**", False)


def test_bare_name():
    assert translate_line("bar") == ("bar", False)


def test_glob_pattern_kept():
    assert translate_line("*.bin") == ("*.bin", False)


def test_leading_slash_dropped():
    # subtree-relative scoping is applied by the composer; translator drops the /
    assert translate_line("/build") == ("build", False)


def test_negation_flagged_and_dropped():
    res = translate_file("keep.txt\n!keep.txt\nignore_me")
    assert "keep.txt" in res.patterns
    assert "ignore_me" in res.patterns
    assert "keep.txt" in res.skipped_negations


def test_comments_and_blank_lines_skipped():
    res = translate_file("# a comment\n\nbuild/\n")
    assert res.patterns == ["build/**"]
    assert res.comments_and_blanks == 2


def test_duplicate_patterns_collapse():
    res = translate_file("*.log\n*.log\n")
    assert res.patterns == ["*.log"]


def test_defensive_inline_comment():
    # gitignore has no inline comments; but if one sneaks in, treat past " #" as comment
    assert translate_line("foo  # trailing") == ("foo", False)
