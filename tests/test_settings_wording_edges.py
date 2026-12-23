"""M1-9 tester: the YAML tab hint, the folder-instead-of-file error and the shipped stack list."""
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import scraper  # noqa: E402

HINT = "That line has a tab: YAML needs spaces, not tabs."


def read_error(tmp_path, content, name="config.local.yaml"):
    p = tmp_path / name
    p.write_bytes(content if isinstance(content, bytes) else content.encode())
    with pytest.raises(scraper.SettingsError) as e:
        scraper._read_mapping(p)
    return str(e.value)


# ---- tab hint ------------------------------------------------------------------------
@pytest.mark.parametrize("content, line", [
    ("positions:\n\t- backend\n", 2),
    ("min_score: 1\nstack:\n  - python\n\t- go\n", 4),
    ("positions:\r\n\t- backend\r\n", 2),              # Windows line ends
    ("a: 1\nb: 2\nc: 3\n\td: 4\n", 4),
    ("positions:\n  - a\n\t\t- b\n", 3),              # two tabs
])
def test_tab_on_the_offending_line_gets_the_hint_once_and_the_right_line(tmp_path, content, line):
    msg = read_error(tmp_path, content)
    assert f"near line {line}." in msg
    assert msg.count(HINT) == 1
    assert "\n" not in msg    # still one line


@pytest.mark.parametrize("content", [
    "# a\ttab in a comment\npositions: [unclosed\n",      # tab on line 1, error is later
    "x: \"a\tb\"\n\ny: [unclosed\n",   # a tab inside quotes is fine
    "positions: [unclosed\n",                              # no tab anywhere
    "positions: [unclosed",                                # no final newline: mark is past the last line
    "key: value\nkey2: [a, b\n",
    "a: b: c\n",
])
def test_no_hint_when_the_offending_line_has_no_tab(tmp_path, content):
    msg = read_error(tmp_path, content)
    assert "tab" not in msg.lower(), msg
    assert msg.startswith("config.local.yaml: not valid YAML")


@pytest.mark.parametrize("content", [
    b"\xff\xfe\x00bad",             # not UTF-8
    "- a\n- b\n",                    # a list, not a mapping
    "just text\n",
])
def test_errors_that_are_not_yaml_syntax_never_get_the_hint(tmp_path, content):
    assert "tab" not in read_error(tmp_path, content).lower()


def test_a_file_with_a_legal_tab_is_read_without_any_error(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text('positions: ["a\tb"]\n# a tab\tin a comment\nmin_score: 3\n')
    assert scraper._read_mapping(p) == {"positions": ["a\tb"], "min_score": 3}


def test_wrong_value_type_in_a_file_with_tabs_is_the_type_error_not_a_tab_hint(tmp_path):
    p = tmp_path / "config.local.yaml"
    p.write_text("min_score: \"a\tb\"\n")
    with pytest.raises(scraper.SettingsError) as e:
        scraper.load_config(p, use_local=False, base=None)
    assert "tab" not in str(e.value).lower()


def test_tab_hint_reaches_the_user_through_main_as_one_stderr_line(tmp_path, capsys):
    bad = tmp_path / "mine.yaml"
    bad.write_text("positions:\n\t- backend\n")
    assert scraper.main(["--config", str(bad)]) == 1
    cap = capsys.readouterr()
    assert HINT in cap.err and cap.err.count("\n") == 1 and "mine.yaml" in cap.err
    assert "Traceback" not in cap.err + cap.out


def test_tab_hint_also_applies_to_the_companies_file(tmp_path, capsys):
    bad = tmp_path / "list.yaml"
    bad.write_text("companies:\n\t- name: X\n")
    cfg = tmp_path / "c.yaml"
    cfg.write_text("positions: [a]\n")
    assert scraper.main(["--config", str(cfg), "--companies", str(bad)]) == 1
    assert HINT in capsys.readouterr().err


def test_tab_hint_never_claims_a_different_line_than_the_one_named(tmp_path):
    msg = read_error(tmp_path, "a: 1\n\tb: 2\nc: [unclosed\n")
    assert "near line 2." in msg and HINT in msg


# ---- folder instead of a file ------------------------------------------------------------
@pytest.mark.parametrize("name", ["config.local.yaml", "companies.local.yaml", "my settings.yaml"])
def test_folder_error_names_the_folder_and_says_what_to_do(tmp_path, name):
    (tmp_path / name).mkdir()
    with pytest.raises(scraper.SettingsError) as e:
        scraper._read_mapping(tmp_path / name)
    msg = str(e.value)
    assert msg.startswith(f"{name}: this is a folder, not a file")
    if name.endswith(".local.yaml"):   # the Docker advice is only for the two local files (R7)
        assert "delete the folder" in msg and "--mount" in msg and "README" in msg
    else:
        assert "--mount" not in msg and "name the YAML file" in msg
    assert "\n" not in msg and "IsADirectoryError" not in msg


def test_folder_error_through_main_for_the_local_config_beside_the_shipped_one(tmp_path, monkeypatch, capsys):
    shipped = tmp_path / "config.yaml"
    shipped.write_text("positions: [a]\n")
    monkeypatch.setattr(scraper, "CONFIG_FILE", shipped)
    monkeypatch.setattr(scraper, "COMPANIES_FILE", tmp_path / "companies.yaml")
    (tmp_path / "companies.yaml").write_text("companies:\n  - name: X\n")
    (tmp_path / "config.local.yaml").mkdir()          # what Docker -v makes for a missing file
    assert scraper.main([]) == 1
    cap = capsys.readouterr()
    assert "config.local.yaml: this is a folder" in cap.err and "Traceback" not in cap.err


def test_folder_error_through_main_for_companies_local(tmp_path, monkeypatch, capsys):
    (tmp_path / "config.yaml").write_text("positions: [a]\n")
    (tmp_path / "companies.yaml").write_text("companies:\n  - name: X\n")
    monkeypatch.setattr(scraper, "CONFIG_FILE", tmp_path / "config.yaml")
    monkeypatch.setattr(scraper, "COMPANIES_FILE", tmp_path / "companies.yaml")
    (tmp_path / "companies.local.yaml").mkdir()
    assert scraper.main([]) == 1
    assert "companies.local.yaml: this is a folder" in capsys.readouterr().err


def test_a_missing_file_is_still_not_a_folder_error(tmp_path):
    with pytest.raises(scraper.SettingsError) as e:
        scraper._read_mapping(tmp_path / "nope.yaml")
    assert "cannot read the file" in str(e.value) and "folder" not in str(e.value)


def test_an_unreadable_file_keeps_its_own_message(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text("positions: [a]\n")
    p.chmod(0)
    try:
        with pytest.raises(scraper.SettingsError) as e:
            scraper._read_mapping(p)
    finally:
        p.chmod(0o600)
    if "cannot read the file" not in str(e.value):
        pytest.skip("running as a user that can read mode 000 files")
    assert "folder" not in str(e.value)


# ---- shipped stack list ----------------------------------------------------------------------
SHIPPED = yaml.safe_load((ROOT / "config.yaml").read_text())


@pytest.mark.parametrize("word", ["go", "rest", "mobile", "full stack", "full-stack", "fullstack",
                                  "android", "ios", "backend", "frontend", "web"])
def test_no_role_or_everyday_word_is_a_stack_entry(word):
    assert word not in [s.lower() for s in SHIPPED["stack"]]


def test_golang_and_the_technology_names_are_still_listed():
    for tech in ("golang", "python", "typescript", "postgres", "kubernetes"):
        assert tech in SHIPPED["stack"]


def test_stack_entries_are_unique_lowercase_single_line_text():
    stack = SHIPPED["stack"]
    assert len(stack) == len(set(stack))
    assert all(isinstance(s, str) and s == s.strip() and s == s.lower() for s in stack)


def job(title, desc, location="Paris"):
    return scraper.Job(company="C", title=title, location=location, url="u", source="s",
                       backers="", team="", remote=False, salary="", posted="", description=desc)


def test_ordinary_english_no_longer_scores_stack_points():
    j = job("Engineer", "We go the extra mile. Rest assured. Mobile first, full stack, full-stack.")
    scraper.score(j, SHIPPED)
    assert j.matched == "" and j.score == 0


def test_full_stack_in_the_title_still_scores_the_title_bonus_exactly_once():
    j = job("Full Stack Engineer", "")
    scraper.score(j, SHIPPED)
    assert j.score == SHIPPED["weights"]["title"] and j.matched == ""


def test_real_technology_words_still_score_two_each():
    j = job("Engineer", "python, golang and postgres on kubernetes")
    scraper.score(j, SHIPPED)
    assert j.matched.split(", ") == ["python", "golang", "postgres", "kubernetes"]
    assert j.score == 4 * SHIPPED["weights"]["stack_hit"]


def test_a_user_who_adds_go_back_in_their_own_stack_still_gets_it():
    cfg = {**SHIPPED, "stack": [*SHIPPED["stack"], "go"]}
    j = job("Engineer", "We write go services")
    scraper.score(j, cfg)
    assert "go" in j.matched


@pytest.mark.parametrize("word", ["react", "swift", "rust", "ruby", "java", "node"])
@pytest.mark.xfail(strict=True, reason="accepted limit: the shipped stack still holds words that are also "
                   "ordinary English (react, swift, rust, ...), the same kind of false hit as go and rest")
def test_ordinary_english_use_of_remaining_stack_words_does_not_score(word):
    j = job("Engineer", f"You will {word} to changes quickly; it was a {word} reply.")
    scraper.score(j, SHIPPED)
    assert j.matched == ""
