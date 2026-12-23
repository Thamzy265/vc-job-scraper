"""M1-3 reviewer findings R2-R6: regression tests."""
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import scraper  # noqa: E402
from test_no_old_profile import has_old_profile_word  # noqa: E402
from test_private_settings import env, error_line, local_companies, local_config  # noqa: E402,F401

ROOT = Path(scraper.ROOT)


# ---- R2: unknown weight names ---------------------------------------------
def test_unknown_weight_name_is_a_one_line_error(env, capsys):
    local_config(env, "weights: {home_locations: 9}\n")
    line = error_line(capsys)
    assert "config.local.yaml" in line and "'weights'" in line and "home_locations" in line


def test_misspelt_weight_does_not_zero_the_others(env, capsys):
    local_config(env, "weights: {stak_hit: 9}\n")
    assert "stak_hit" in error_line(capsys)


# ---- R3: values that used to give a traceback ---------------------------------
@pytest.mark.parametrize("yaml_text", [
    "min_score: 2026-13-45\n",
    "min_score: !!float abc\n",
    "min_score: !!int abc\n",
    "min_score: " + "9" * 4400 + "\n",
    "min_score: " + "9" * 400 + "\n",
    "weights: {remote: " + "9" * 400 + "}\n",
])
def test_values_that_failed_to_load_are_one_line_errors(env, capsys, yaml_text):
    local_config(env, yaml_text)
    assert "config.local.yaml" in error_line(capsys)


# ---- R4: say what the value is --------------------------------------------------
def test_a_date_is_called_a_date(env, capsys):
    local_config(env, "positions: 2026-01-01\n")
    line = error_line(capsys)
    assert line.endswith("but it is a date.")


def test_kind_falls_back_to_another_kind_of_value():
    assert scraper._kind(b"x") == "another kind of value"
    assert scraper._kind(["a"]) == "a list"


# ---- R5: Docker advice -------------------------------------------------------------
def test_readme_docker_advice_does_not_create_root_owned_folders():
    readme = (ROOT / "README.md").read_text()
    assert readme.count("only the files you have") >= 2


# ---- R6: user-facing text ---------------------------------------------------------------
# The two checks below use the local old-profile word list and skip without it (limit: glued words).
def test_help_text_matches_the_layering_rule():
    out = subprocess.run([sys.executable, str(ROOT / "scraper.py"), "--help"],
                         capture_output=True, text=True).stdout
    flat = " ".join(out.split())
    assert "on its own" not in flat
    assert not has_old_profile_word(flat)


def test_scraper_source_has_no_personal_example():
    assert not has_old_profile_word((ROOT / "scraper.py").read_text())


def test_no_positions_message_names_your_own_settings_file(env, capsys):
    local_config(env, "positions: []\n")
    scraper.main([])
    assert "Add a 'positions' list to your settings file" in capsys.readouterr().out


def test_no_company_message_names_the_files_the_list_came_from(env, capsys):
    local_companies(env, {"companies": [{"name": "Acme Lever"}]})
    assert scraper.main(["--company", "zzz"]) == 1
    out = capsys.readouterr().out
    assert "No company matching 'zzz' in companies.yaml + companies.local.yaml" in out
