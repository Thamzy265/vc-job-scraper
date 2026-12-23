"""M1-3: private settings files (config.local.yaml, companies.local.yaml), list-shaped settings
(reviewer C6) and the neutral shipped examples (D7).

Merge rules under test:
  * config: each top-level key in config.local.yaml replaces that key in config.yaml as a whole
    (no deep merge); keys not in the local file keep the shipped value.
  * companies: the `companies` list in companies.local.yaml replaces the shipped list.
  * a file given with --config / --companies is used alone (no local lookup).
"""
import re
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import scraper  # noqa: E402
from test_scraper import FakeSession  # noqa: E402
from test_no_old_profile import has_old_profile_word  # noqa: E402

ROOT = Path(scraper.ROOT)

SHIPPED_CFG = {
    "positions": ["engineer", "developer"],
    "exclude_titles": ["intern"],
    "include_locations": ["london", "uk"],
    "exclude_locations": ["usa"],
    "accept_unspecified_remote": True,
    "home_locations": ["london"],
    "stack": ["python", "node"],
    "seniority_bonus": ["senior"],
    "title_bonus": ["full stack"],
    "weights": {"stack_hit": 2, "seniority": 4, "title": 5, "home_location": 4,
                "remote": 3, "has_salary": 1},
    "min_score": 0,
}
SHIPPED_COMPANIES = [{"name": "AcmeGH"}, {"name": "Acme Ashby"}]

CONFIG_LIST_KEYS = ["positions", "exclude_titles", "include_locations", "exclude_locations",
                    "home_locations", "stack", "seniority_bonus", "title_bonus"]


@pytest.fixture
def env(tmp_path, monkeypatch):
    """Shipped files in tmp_path, used as the tool's defaults. No state or output in the repo."""
    d = tmp_path / "repo"
    d.mkdir()
    (d / "config.yaml").write_text(yaml.safe_dump(SHIPPED_CFG))
    (d / "companies.yaml").write_text(yaml.safe_dump({"companies": SHIPPED_COMPANIES}))
    monkeypatch.setattr(scraper, "CONFIG_FILE", d / "config.yaml", raising=False)
    monkeypatch.setattr(scraper, "COMPANIES_FILE", d / "companies.yaml", raising=False)
    monkeypatch.setattr(scraper, "STATE_FILE", tmp_path / "state" / "seen.json")
    monkeypatch.setattr(scraper, "DISCOVERY_CACHE", tmp_path / "state" / "cache.json")
    monkeypatch.setattr(scraper, "OUT_DIR", tmp_path / "output")
    monkeypatch.setattr(scraper, "make_session", FakeSession)
    monkeypatch.delenv("POSITIONS", raising=False)
    return d


def local_config(env, data):
    (env / "config.local.yaml").write_text(data if isinstance(data, str) else yaml.safe_dump(data))


def local_companies(env, data):
    (env / "companies.local.yaml").write_text(data if isinstance(data, str) else yaml.safe_dump(data))


def cli_fails(capsys, *argv):
    code = scraper.main(list(argv))
    cap = capsys.readouterr()
    return code, cap.out + cap.err


def error_line(capsys, *argv):
    """Runs main(), expects exit 1 and a one-line error with no traceback."""
    code, text = cli_fails(capsys, *argv)
    assert code == 1
    assert "Traceback" not in text
    lines = [ln for ln in text.splitlines() if ln.strip()]
    assert len(lines) == 1, lines
    return lines[0]


# ---- 3. no private files: exactly the shipped defaults -------------------
def test_no_local_files_uses_shipped_defaults(env, capsys):
    cfg, files = scraper.load_config(env / "config.yaml")
    assert cfg == SHIPPED_CFG
    assert files == ["config.yaml"]
    companies, files = scraper.load_companies(env / "companies.yaml")
    assert companies == SHIPPED_COMPANIES
    assert files == ["companies.yaml"]


def test_main_without_local_files_prints_one_settings_line(env, capsys):
    assert scraper.main([]) == 0
    out = capsys.readouterr().out
    lines = [ln for ln in out.splitlines() if ln.startswith("Settings")]
    assert lines == ["Settings: config.yaml, companies.yaml"]
    assert "Scanning 2 companies" in out


# ---- 1. merge rules --------------------------------------------------------
def test_local_config_keys_replace_shipped_keys_one_for_one(env):
    local_config(env, {"positions": ["elixir developer"], "stack": ["scala"]})
    cfg, files = scraper.load_config(env / "config.yaml")
    assert cfg["positions"] == ["elixir developer"]
    assert cfg["stack"] == ["scala"]                      # replaced, not appended
    assert cfg["exclude_titles"] == ["intern"]            # untouched keys keep the shipped value
    assert cfg["include_locations"] == ["london", "uk"]
    assert files == ["config.yaml", "config.local.yaml"]


def test_local_config_has_no_deep_merge(env):
    local_config(env, {"weights": {"stack_hit": 9}})
    cfg, _ = scraper.load_config(env / "config.yaml")
    # The whole mapping is replaced; weights not given count as 0 (not inherited).
    assert cfg["weights"] == {"stack_hit": 9, "seniority": 0, "title": 0, "home_location": 0,
                              "remote": 0, "has_salary": 0}


def test_local_companies_replace_the_shipped_list(env, capsys):
    local_companies(env, {"companies": [{"name": "Acme Lever", "slugs": ["acmelever"]}]})
    companies, files = scraper.load_companies(env / "companies.yaml")
    assert [c["name"] for c in companies] == ["Acme Lever"]
    assert files == ["companies.yaml", "companies.local.yaml"]
    assert scraper.main(["--all"]) == 0
    out = capsys.readouterr().out
    assert "Scanning 1 companies" in out
    assert "Settings: config.yaml, companies.yaml + companies.local.yaml" in out


def test_main_uses_local_positions_and_says_so(env, capsys):
    local_config(env, {"positions": ["elixir developer"]})
    assert scraper.main([]) == 0
    out = capsys.readouterr().out
    assert "Settings: config.yaml + config.local.yaml, companies.yaml" in out
    assert "Positions: elixir developer" in out


def test_positions_flag_and_env_still_win_over_local(env, capsys, monkeypatch):
    local_config(env, {"positions": ["from local"]})
    scraper.main(["--positions", "from flag"])
    assert "Positions: from flag" in capsys.readouterr().out
    monkeypatch.setenv("POSITIONS", "from env")
    scraper.main([])
    assert "Positions: from env" in capsys.readouterr().out


def test_explicit_config_path_bypasses_local_lookup(env, capsys):
    local_config(env, {"positions": ["from local"]})
    local_companies(env, {"companies": [{"name": "Only Local"}]})
    assert scraper.main(["--config", str(env / "config.yaml"),
                         "--companies", str(env / "companies.yaml")]) == 0
    out = capsys.readouterr().out
    assert "Settings: config.yaml, companies.yaml" in out
    assert "Positions: engineer, developer" in out
    assert "Scanning 2 companies" in out


def test_explicit_config_does_not_stop_companies_local_lookup(env, capsys):
    local_companies(env, {"companies": [{"name": "Only Local"}]})
    assert scraper.main(["--config", str(env / "config.yaml")]) == 0
    assert "Scanning 1 companies" in capsys.readouterr().out


# ---- 4. empty, missing and broken local files -----------------------------
@pytest.mark.parametrize("content", ["", "   \n", "# only a comment\n", "---\n", "{}\n"])
def test_empty_local_config_is_ignored(env, content, capsys):
    local_config(env, content)
    cfg, files = scraper.load_config(env / "config.yaml")
    assert cfg == SHIPPED_CFG
    assert files == ["config.yaml", "config.local.yaml (empty, ignored)"]


@pytest.mark.parametrize("content", ["", "# only a comment\n"])
def test_empty_local_companies_file_is_ignored(env, content):
    local_companies(env, content)
    companies, files = scraper.load_companies(env / "companies.yaml")
    assert companies == SHIPPED_COMPANIES
    assert files == ["companies.yaml", "companies.local.yaml (empty, ignored)"]


@pytest.mark.parametrize("content", ["- a\n- b\n", "just text\n", "42\n"])
def test_local_config_that_is_not_a_mapping_is_an_error(env, capsys, content):
    local_config(env, content)
    line = error_line(capsys)
    assert "config.local.yaml" in line and "mapping" in line


@pytest.mark.parametrize("content", ["- a\n", "just text\n"])
def test_local_companies_that_is_not_a_mapping_is_an_error(env, capsys, content):
    local_companies(env, content)
    line = error_line(capsys)
    assert "companies.local.yaml" in line and "mapping" in line


def test_invalid_yaml_is_a_one_line_error_naming_the_file(env, capsys):
    local_config(env, "positions: [unclosed\n")
    line = error_line(capsys)
    assert "config.local.yaml" in line


def test_unreadable_settings_path_is_a_one_line_error(env, capsys):
    (env / "config.local.yaml").mkdir()          # a folder where a file should be
    line = error_line(capsys)
    assert "config.local.yaml" in line


def test_shipped_file_errors_name_the_shipped_file(env, capsys):
    (env / "config.yaml").write_text("- not\n- a mapping\n")
    assert "config.yaml" in error_line(capsys)


def test_companies_file_without_companies_key_is_an_error(env, capsys):
    local_companies(env, {"other": 1})
    line = error_line(capsys)
    assert "companies.local.yaml" in line and "companies" in line


@pytest.mark.parametrize("value", [{"a": 1}, "text", 5, None])
def test_companies_key_must_be_a_list(env, capsys, value):
    local_companies(env, {"companies": value})
    line = error_line(capsys)
    assert "companies.local.yaml" in line and "'companies'" in line


@pytest.mark.parametrize("entry", ["Monzo", 7, ["a"], {"backers": ["X"]}, {"name": ""}, {"name": 3}])
def test_company_entry_needs_a_name(env, capsys, entry):
    local_companies(env, {"companies": [{"name": "Fine"}, entry]})
    line = error_line(capsys)
    assert "companies.local.yaml" in line and "companies[2]" in line


def test_unknown_ats_is_an_error_naming_the_company(env, capsys):
    local_companies(env, {"companies": [{"name": "X", "ats": "taleo", "slug": "x"}]})
    line = error_line(capsys)
    assert "companies.local.yaml" in line and "ats" in line and "taleo" in line


# ---- 4. one value where a list is expected (reviewer C6) -------------------
@pytest.mark.parametrize("key", CONFIG_LIST_KEYS)
def test_config_single_value_is_a_list_of_one(env, key):
    local_config(env, {key: "remote uk"} if key != "positions" else {key: "backend"})
    cfg, _ = scraper.load_config(env / "config.yaml")
    assert cfg[key] == (["backend"] if key == "positions" else ["remote uk"])


def test_legacy_include_titles_single_value_is_a_list_of_one(env):
    local_config(env, {"include_titles": "backend"})
    cfg, _ = scraper.load_config(env / "config.yaml")
    assert cfg["include_titles"] == ["backend"]


def test_single_value_in_the_shipped_file_is_also_read_as_one(env):
    (env / "config.yaml").write_text(yaml.safe_dump({**SHIPPED_CFG, "exclude_titles": "intern"}))
    cfg, _ = scraper.load_config(env / "config.yaml")
    assert cfg["exclude_titles"] == ["intern"]


@pytest.mark.parametrize("key", ["backers", "slugs"])
def test_company_single_value_is_a_list_of_one(env, key):
    local_companies(env, {"companies": [{"name": "Monzo", key: "Accel"}]})
    companies, _ = scraper.load_companies(env / "companies.yaml")
    assert companies[0][key] == ["Accel"]


def test_company_single_backer_is_not_shown_letter_by_letter(env, capsys, tmp_path):
    local_companies(env, {"companies": [{"name": "AcmeGH", "backers": "Accel"}]})
    assert scraper.main(["--all"]) == 0
    assert "A, c, c, e, l" not in (tmp_path / "output" / "report.html").read_text()
    assert "Accel" in (tmp_path / "output" / "report.html").read_text()


@pytest.mark.parametrize("key", CONFIG_LIST_KEYS)
def test_empty_list_value_is_an_empty_list(env, key):
    local_config(env, f"{key}:\n")
    cfg, _ = scraper.load_config(env / "config.yaml")
    assert cfg[key] == []


@pytest.mark.parametrize("key", CONFIG_LIST_KEYS)
@pytest.mark.parametrize("value, kind", [({"a": 1}, "mapping"), (5, "number"), (True, "yes/no")])
def test_config_list_key_with_wrong_type_is_a_clear_error(env, capsys, key, value, kind):
    local_config(env, {key: value})
    line = error_line(capsys)
    assert "config.local.yaml" in line and f"'{key}'" in line


@pytest.mark.parametrize("item", [{"a": 1}, ["x"], 5, None])
def test_config_list_item_with_wrong_type_is_a_clear_error(env, capsys, item):
    local_config(env, {"stack": ["python", item]})
    line = error_line(capsys)
    assert "config.local.yaml" in line and "'stack'" in line


@pytest.mark.parametrize("key", ["backers", "slugs"])
@pytest.mark.parametrize("value", [{"a": 1}, 5, True, [{"a": 1}]])
def test_company_list_key_with_wrong_type_is_a_clear_error(env, capsys, key, value):
    local_companies(env, {"companies": [{"name": "Fine"}, {"name": "Monzo", key: value}]})
    line = error_line(capsys)
    assert "companies.local.yaml" in line and f"'{key}'" in line and "Monzo" in line


def test_error_names_the_shipped_file_when_the_mistake_is_there(env, capsys):
    (env / "companies.yaml").write_text(yaml.safe_dump({"companies": [{"name": "X", "slugs": 3}]}))
    line = error_line(capsys)
    assert line.startswith("companies.yaml") or "companies.yaml:" in line


@pytest.mark.parametrize("key, value", [("min_score", "high"), ("min_score", True),
                                        ("accept_unspecified_remote", "false"),
                                        ("weights", [1, 2]), ("weights", {"remote": "lots"})])
def test_other_setting_types_are_checked(env, capsys, key, value):
    local_config(env, {key: value})
    line = error_line(capsys)
    assert "config.local.yaml" in line and f"'{key}'" in line


def test_blank_list_items_are_dropped(env):
    local_config(env, {"exclude_titles": ["intern", "", "  "]})
    cfg, _ = scraper.load_config(env / "config.yaml")
    assert cfg["exclude_titles"] == ["intern"]


# ---- 2. git ignore and GitHub Actions --------------------------------------
def test_gitignore_lists_both_local_files():
    lines = [ln.strip() for ln in (ROOT / ".gitignore").read_text().splitlines()]
    assert "config.local.yaml" in lines and "companies.local.yaml" in lines


def test_workflow_runs_the_scraper_from_the_repo_root():
    raw = (ROOT / ".github" / "workflows" / "daily.yml").read_text()
    assert "- run: python scraper.py" in raw
    assert "working-directory" not in raw


# ---- 5. neutral shipped examples (D7) --------------------------------------
@pytest.mark.parametrize("name", ["config.yaml", "companies.yaml"])
def test_shipped_examples_are_neutral(name):
    # The old profile's words come from the local list (skips when absent); none is named here.
    # Limit: a word glued into a longer word is not caught (see test_no_old_profile.py).
    text = (ROOT / name).read_text()
    assert not has_old_profile_word(text), f"{name} still holds an old-profile word"
    assert "example" in text.lower()


def test_shipped_files_load_cleanly_and_keep_every_setting():
    cfg, files = scraper.load_config(ROOT / "config.yaml", use_local=False)
    assert files == ["config.yaml"]
    for key in CONFIG_LIST_KEYS + ["accept_unspecified_remote", "weights", "min_score"]:
        assert key in cfg, key
    assert set(cfg["weights"]) == set(SHIPPED_CFG["weights"])
    companies, _ = scraper.load_companies(ROOT / "companies.yaml", use_local=False)
    assert any(c["name"].lower() == "gocardless" for c in companies)
    assert len(companies) >= 5


def test_every_shipped_setting_has_a_comment():
    lines = (ROOT / "config.yaml").read_text().splitlines()
    for i, ln in enumerate(lines):
        if re.match(r"^[a-z_]+:", ln):
            assert i > 0 and lines[i - 1].lstrip().startswith("#"), f"no comment above: {ln}"


# ---- README ------------------------------------------------------------------
def test_readme_explains_private_settings():
    readme = (ROOT / "README.md").read_text()
    assert "## Your own settings" in readme
    for needle in ("config.local.yaml", "companies.local.yaml", "git add -f"):
        assert needle in readme
