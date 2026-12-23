"""M1-9: settings wording (M1-3 QA): tab hint, folder error, shipped stack list."""
import os
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import scraper  # noqa: E402


def test_yaml_error_hints_at_tabs_when_the_line_has_one(tmp_path):
    p = tmp_path / "config.local.yaml"
    p.write_text("positions:\n\t- backend\n")
    with pytest.raises(scraper.SettingsError) as e:
        scraper._read_mapping(p)
    assert "tab" in str(e.value) and "line 2" in str(e.value)


def test_yaml_error_has_no_tab_hint_otherwise(tmp_path):
    p = tmp_path / "config.local.yaml"
    p.write_text("positions: [unclosed\n")
    with pytest.raises(scraper.SettingsError) as e:
        scraper._read_mapping(p)
    assert "tab" not in str(e.value)


def test_folder_instead_of_file_says_delete_it_and_use_mount(tmp_path):
    p = tmp_path / "config.local.yaml"
    p.mkdir()
    with pytest.raises(scraper.SettingsError) as e:
        scraper._read_mapping(p)
    msg = str(e.value)
    assert "folder" in msg and "delete" in msg and "--mount" in msg


def test_shipped_stack_has_no_role_words_or_ambiguous_words():
    stack = yaml.safe_load((ROOT / "config.yaml").read_text())["stack"]
    for word in ("mobile", "full stack", "full-stack", "go", "rest"):
        assert word not in stack




# ---- review R7: the Docker advice is only for the two local settings files ----------------
@pytest.mark.parametrize("name", ["config.local.yaml", "companies.local.yaml"])
def test_folder_error_for_the_local_files_has_the_docker_advice(tmp_path, name):
    (tmp_path / name).mkdir()
    with pytest.raises(scraper.SettingsError) as e:
        scraper._read_mapping(tmp_path / name)
    assert "--mount" in str(e.value) and "delete the folder" in str(e.value)


@pytest.mark.parametrize("name", ["team.yaml", "config.yaml", "my settings.yaml"])
def test_folder_error_for_any_other_file_names_the_yaml_file_instead(tmp_path, name):
    (tmp_path / name).mkdir()
    with pytest.raises(scraper.SettingsError) as e:
        scraper._read_mapping(tmp_path / name)
    msg = str(e.value)
    assert msg.startswith(f"{name}: this is a folder, not a file")
    assert "name the YAML file" in msg and "--mount" not in msg and "Docker" not in msg


# ---- review R8: a folder the user cannot enter is a one-line error, not a traceback --------
@pytest.mark.skipif(os.geteuid() == 0, reason="root can enter any folder")
def test_unreadable_folder_is_a_settings_error_not_a_traceback(tmp_path):
    locked = tmp_path / "locked"
    locked.mkdir()
    (locked / "team.yaml").write_text("positions: [a]\n")
    locked.chmod(0)
    try:
        with pytest.raises(scraper.SettingsError) as e:
            scraper._read_mapping(locked / "team.yaml")
    finally:
        locked.chmod(0o755)
    msg = str(e.value)
    assert msg.startswith("team.yaml: cannot read the file") and "\n" not in msg


@pytest.mark.skipif(os.geteuid() == 0, reason="root can enter any folder")
def test_unreadable_folder_through_main_exits_1_with_one_line(tmp_path, capsys):
    locked = tmp_path / "locked"
    locked.mkdir()
    (locked / "team.yaml").write_text("positions: [a]\n")
    locked.chmod(0)
    try:
        assert scraper.main(["--config", str(locked / "team.yaml")]) == 1
    finally:
        locked.chmod(0o755)
    err = capsys.readouterr().err
    assert "Traceback" not in err and "team.yaml" in err and len(err.strip().splitlines()) == 1
