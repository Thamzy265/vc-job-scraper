"""M1-3 edge, failure and abuse tests for the private settings files (independent of
tests/test_private_settings.py).

Rules under test (from the developer's brief):
  * config.local.yaml keys replace shipped keys whole; `weights` is replaced whole (missing = 0).
  * the `companies` list in companies.local.yaml replaces the shipped list.
  * --config / --companies use exactly the named file; --positions / POSITIONS win over files.
  * empty / comment-only / {} local files are ignored (noted on the Settings line).
  * bad local files give a one-line error and exit 1, never a traceback.

Defects found in the first pass (F1-F5) are fixed; their repro tests are now plain tests.
No test writes a settings file into the repo root: everything lives under tmp_path.
"""
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import scraper  # noqa: E402
from test_scraper import FakeSession  # noqa: E402

REPO = Path(scraper.ROOT)
PYTHON = sys.executable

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
ALL_WEIGHTS = {"stack_hit", "seniority", "title", "home_location", "remote", "has_salary"}


@pytest.fixture
def env(tmp_path, monkeypatch):
    """A fake repo folder with a space in its name, used as the tool's defaults."""
    d = tmp_path / "my repo dir"
    d.mkdir()
    (d / "config.yaml").write_text(yaml.safe_dump(SHIPPED_CFG))
    (d / "companies.yaml").write_text(yaml.safe_dump({"companies": SHIPPED_COMPANIES}))
    monkeypatch.setattr(scraper, "CONFIG_FILE", d / "config.yaml")
    monkeypatch.setattr(scraper, "COMPANIES_FILE", d / "companies.yaml")
    monkeypatch.setattr(scraper, "STATE_FILE", tmp_path / "state" / "seen.json")
    monkeypatch.setattr(scraper, "DISCOVERY_CACHE", tmp_path / "state" / "cache.json")
    monkeypatch.setattr(scraper, "OUT_DIR", tmp_path / "output")
    monkeypatch.setattr(scraper, "make_session", FakeSession)
    monkeypatch.delenv("POSITIONS", raising=False)
    return d


def write_local(env, name, data):
    path = env / name
    if isinstance(data, bytes):
        path.write_bytes(data)
    else:
        path.write_text(data if isinstance(data, str) else yaml.safe_dump(data), encoding="utf-8")
    return path


def lcfg(env, data):
    return write_local(env, "config.local.yaml", data)


def lcomp(env, data):
    return write_local(env, "companies.local.yaml", data)


def load_cfg(env):
    return scraper.load_config(env / "config.yaml")[0]


def load_comp(env):
    return scraper.load_companies(env / "companies.yaml")[0]


def run_main(capsys, *argv):
    code = scraper.main(list(argv))
    cap = capsys.readouterr()
    return code, cap.out, cap.err


def one_line_error(capsys, *argv):
    """main() must exit 1 with exactly one non-empty line and no traceback."""
    code, out, err = run_main(capsys, *argv)
    text = out + err
    assert code == 1, text
    assert "Traceback" not in text
    lines = [ln for ln in text.splitlines() if ln.strip()]
    assert len(lines) == 1, lines
    return lines[0]


# =========================================================================
# YAML oddities
# =========================================================================
@pytest.mark.parametrize("literal, expected", [
    ("yes", True), ("Yes", True), ("on", True), ("true", True), ("True", True),
    ("no", False), ("off", False), ("false", False),
])
def test_yaml_boolean_spellings_are_accepted(env, literal, expected):
    lcfg(env, f"accept_unspecified_remote: {literal}\n")
    assert load_cfg(env)["accept_unspecified_remote"] is expected


@pytest.mark.parametrize("literal", ['"yes"', '"true"', "1", "0", "null", "~"])
def test_non_boolean_accept_unspecified_remote_is_one_line_error(env, capsys, literal):
    lcfg(env, f"accept_unspecified_remote: {literal}\n")
    line = one_line_error(capsys)
    assert "config.local.yaml" in line and "accept_unspecified_remote" in line


@pytest.mark.parametrize("key", ["positions", "exclude_titles", "include_locations",
                                 "exclude_locations", "home_locations", "stack",
                                 "seniority_bonus", "title_bonus"])
@pytest.mark.parametrize("literal", ["null", "~", ""])
def test_null_list_setting_is_an_empty_list(env, key, literal):
    lcfg(env, f"{key}: {literal}\n")
    assert load_cfg(env)[key] == []


@pytest.mark.parametrize("key, literal", [("min_score", "null"), ("weights", "null"),
                                          ("min_score", "~")])
def test_null_scalar_or_mapping_setting_is_a_clear_error(env, capsys, key, literal):
    lcfg(env, f"{key}: {literal}\n")
    line = one_line_error(capsys)
    assert "config.local.yaml" in line and key in line


def test_anchors_and_aliases_are_expanded(env):
    lcfg(env, "shared: &s [alpha, beta]\npositions: *s\nstack: *s\n")
    cfg = load_cfg(env)
    assert cfg["positions"] == ["alpha", "beta"]
    assert cfg["stack"] == ["alpha", "beta"]


def test_alias_to_a_mapping_is_not_a_list(env, capsys):
    lcfg(env, "m: &m {a: 1}\nstack: *m\n")
    line = one_line_error(capsys)
    assert "stack" in line


def test_alias_expansion_bomb_ends_in_one_line_error_not_a_hang(env, capsys):
    # Each level is 4 references to the previous one: only 4**6 refs, but nesting is rejected.
    bomb = "a: &a [x, x, x, x]\n"
    prev = "a"
    for name in "bcdef":
        bomb += f"{name}: &{name} [*{prev}, *{prev}, *{prev}, *{prev}]\n"
        prev = name
    bomb += f"positions: *{prev}\n"
    lcfg(env, bomb)
    started = time.time()
    line = one_line_error(capsys)
    assert time.time() - started < 10
    assert "positions" in line


def test_duplicate_key_last_one_wins_without_crashing(env):
    # Regression lock: PyYAML keeps the last duplicate silently. Documented so a switch to a
    # stricter loader is a deliberate decision.
    lcfg(env, "positions: [first]\npositions: [second]\n")
    assert load_cfg(env)["positions"] == ["second"]


def test_utf8_bom_is_tolerated(env):
    lcfg(env, b"\xef\xbb\xbfpositions: [elixir]\n")
    assert load_cfg(env)["positions"] == ["elixir"]


def test_utf8_bom_on_companies_is_tolerated(env):
    lcomp(env, b"\xef\xbb\xbfcompanies:\n  - name: Zed\n")
    assert [c["name"] for c in load_comp(env)] == ["Zed"]


def test_crlf_line_endings_are_tolerated(env):
    lcfg(env, b"positions:\r\n  - elixir\r\n  - scala\r\nmin_score: 3\r\n")
    cfg = load_cfg(env)
    assert cfg["positions"] == ["elixir", "scala"]
    assert cfg["min_score"] == 3


def test_crlf_companies_are_tolerated(env):
    lcomp(env, b"companies:\r\n  - name: Zed\r\n    slugs: [zed]\r\n")
    assert load_comp(env) == [{"name": "Zed", "slugs": ["zed"]}]


def test_tab_indentation_is_a_one_line_error_naming_the_file(env, capsys):
    lcfg(env, "positions:\n\t- elixir\n")
    line = one_line_error(capsys)
    assert "config.local.yaml" in line and "not valid YAML" in line


def test_empty_file_with_only_a_bom_is_ignored(env, capsys):
    lcfg(env, b"\xef\xbb\xbf")
    code, out, _ = run_main(capsys)
    assert code == 0
    assert "config.local.yaml (empty, ignored)" in out


@pytest.mark.parametrize("content", ["", "\n\n", "   \n", "# only a comment\n", "{}\n",
                                     "---\n", "null\n", "~\n"])
def test_empty_ish_local_config_is_ignored_with_a_note(env, capsys, content):
    lcfg(env, content)
    code, out, _ = run_main(capsys)
    assert code == 0
    assert "Settings: config.yaml + config.local.yaml (empty, ignored), companies.yaml" in out
    assert load_cfg(env) == scraper.load_config(env / "config.yaml", use_local=False)[0]


@pytest.mark.parametrize("content", ["", "# nothing yet\n", "{}\n"])
def test_empty_ish_local_companies_is_ignored_with_a_note(env, capsys, content):
    lcomp(env, content)
    code, out, _ = run_main(capsys)
    assert code == 0
    assert "companies.yaml + companies.local.yaml (empty, ignored)" in out
    assert "Scanning 2 companies" in out


def test_multi_document_yaml_is_one_line_error(env, capsys):
    lcfg(env, "positions: [a]\n---\npositions: [b]\n")
    assert "not valid YAML" in one_line_error(capsys)


def test_python_object_tag_is_refused_and_never_executed(env, capsys, tmp_path):
    marker = tmp_path / "pwned"
    lcfg(env, f"positions: !!python/object/apply:os.system ['touch {marker}']\n")
    line = one_line_error(capsys)
    assert "config.local.yaml" in line
    assert not marker.exists()


@pytest.mark.parametrize("content", [b"\xff\xfe\x00\x01", b"positions: [\xe9]\n"])
def test_non_utf8_bytes_are_a_one_line_error(env, capsys, content):
    lcfg(env, content)
    line = one_line_error(capsys)
    assert "config.local.yaml" in line


@pytest.mark.parametrize("content", ["- a\n- b\n", "just text\n", "42\n", "true\n"])
def test_top_level_that_is_not_a_mapping_is_one_line_error(env, capsys, content):
    lcfg(env, content)
    line = one_line_error(capsys)
    assert "config.local.yaml" in line and "mapping" in line


def test_very_large_comment_only_tail_file_loads_quickly(env):
    lcfg(env, "positions: [elixir]\n" + "# padding padding padding padding\n" * 120_000)
    started = time.time()
    assert load_cfg(env)["positions"] == ["elixir"]
    assert time.time() - started < 15


def test_very_large_list_loads_and_keeps_every_item(env):
    n = 50_000
    lcfg(env, "stack:\n" + "".join(f"  - tech{i}\n" for i in range(n)))
    started = time.time()
    assert len(load_cfg(env)["stack"]) == n
    assert time.time() - started < 15


def test_local_file_without_read_permission_is_a_one_line_error(env, capsys):
    path = lcfg(env, "positions: [x]\n")
    path.chmod(0)
    try:
        line = one_line_error(capsys)
    finally:
        path.chmod(0o644)
    assert "config.local.yaml" in line and "cannot read" in line


def test_symlinked_shipped_file_looks_for_local_beside_the_link(env, tmp_path):
    # The local file is searched next to the name that was given, not next to the link target.
    target_dir = tmp_path / "target"
    target_dir.mkdir()
    (target_dir / "config.yaml").write_text(yaml.safe_dump(SHIPPED_CFG))
    (target_dir / "config.local.yaml").write_text("positions: [from-target]\n")
    link_dir = tmp_path / "link"
    link_dir.mkdir()
    (link_dir / "config.yaml").symlink_to(target_dir / "config.yaml")
    (link_dir / "config.local.yaml").write_text("positions: [from-link]\n")
    cfg, files = scraper.load_config(link_dir / "config.yaml")
    assert cfg["positions"] == ["from-link"]
    assert files == ["config.yaml", "config.local.yaml"]


def test_missing_shipped_config_is_a_one_line_error(env, capsys):
    (env / "config.yaml").unlink()
    line = one_line_error(capsys)
    assert "config.yaml" in line and "cannot read" in line


# =========================================================================
# --config / --companies: exactly the named file
# =========================================================================
def test_named_config_ignores_a_broken_sibling_local_file(env, tmp_path, capsys):
    lcfg(env, "this: [is: not valid")
    named = tmp_path / "mine.yaml"
    named.write_text(yaml.safe_dump(SHIPPED_CFG))
    code, out, _ = run_main(capsys, "--config", str(named))
    assert code == 0
    assert "Settings: mine.yaml, companies.yaml" in out


def test_named_companies_ignores_a_broken_sibling_local_file(env, tmp_path, capsys):
    lcomp(env, "companies: [unclosed")
    named = tmp_path / "list.yaml"
    named.write_text(yaml.safe_dump({"companies": [{"name": "AcmeGH"}]}))
    code, out, _ = run_main(capsys, "--companies", str(named))
    assert code == 0
    assert "Settings: config.yaml, list.yaml" in out
    assert "Scanning 1 companies" in out


def test_named_config_that_is_itself_a_local_file_gets_no_second_local(env, tmp_path, capsys):
    # --config config.local.yaml must not look for config.local.local.yaml.
    named = tmp_path / "config.local.yaml"
    named.write_text(yaml.safe_dump(SHIPPED_CFG))
    (tmp_path / "config.local.local.yaml").write_text("positions: [should-not-load]\n")
    code, out, _ = run_main(capsys, "--config", str(named))
    assert code == 0
    assert "should-not-load" not in out


def test_named_config_that_does_not_exist_is_a_one_line_error(env, tmp_path, capsys):
    line = one_line_error(capsys, "--config", str(tmp_path / "nope.yaml"))
    assert "nope.yaml" in line


def test_named_companies_that_is_a_directory_is_a_one_line_error(env, tmp_path, capsys):
    line = one_line_error(capsys, "--companies", str(tmp_path))
    assert "folder" in line and "name the YAML file" in line   # R7: no Docker advice here


def test_named_relative_config_is_resolved_from_the_working_directory(env, tmp_path,
                                                                       monkeypatch, capsys):
    work = tmp_path / "work"
    work.mkdir()
    (work / "mine.yaml").write_text(yaml.safe_dump({**SHIPPED_CFG, "positions": ["relative"]}))
    monkeypatch.chdir(work)
    code, out, _ = run_main(capsys, "--config", "mine.yaml")
    assert code == 0
    assert "Positions: relative" in out


def test_named_empty_config_does_not_crash(env, tmp_path, capsys):
    named = tmp_path / "empty.yaml"
    named.write_text("")
    code, out, err = run_main(capsys, "--config", str(named), "--positions", "engineer")
    assert code in (0, 1)


# =========================================================================
# Precedence: --positions / POSITIONS
# =========================================================================
def test_positions_flag_beats_env_beats_local_beats_shipped(env, monkeypatch, capsys):
    lcfg(env, {"positions": ["local-pos"]})
    code, out, _ = run_main(capsys)
    assert "Positions: local-pos" in out
    monkeypatch.setenv("POSITIONS", "env-pos, other")
    code, out, _ = run_main(capsys)
    assert "Positions: env-pos, other" in out
    code, out, _ = run_main(capsys, "--positions", "flag-pos")
    assert "Positions: flag-pos" in out


def test_positions_flag_does_not_rescue_an_invalid_local_file(env, capsys):
    lcfg(env, "stack: 5\n")
    line = one_line_error(capsys, "--positions", "elixir")
    assert "config.local.yaml" in line


def test_empty_positions_flag_value_falls_back_to_the_files(env, capsys):
    lcfg(env, {"positions": ["local-pos"]})
    code, out, _ = run_main(capsys, "--positions", " , ")
    assert code == 0
    assert "Positions: local-pos" in out


def test_positions_empty_string_means_no_positions_and_exit_1(env, capsys):
    lcfg(env, 'positions: ""\n')
    code, out, _ = run_main(capsys)
    assert code == 1
    assert "No positions set" in out
    assert "Traceback" not in out


def test_positions_empty_string_still_runs_with_all(env, capsys):
    lcfg(env, 'positions: ""\n')
    code, out, _ = run_main(capsys, "--all")
    assert code == 0
    assert "Scanning 2 companies" in out


def test_positions_as_one_comma_string_is_split(env):
    lcfg(env, "positions: 'Elixir Developer, Backend'\n")
    assert scraper.wanted_positions(load_cfg(env)) == ["elixir developer", "backend"]


def test_legacy_include_titles_in_local_file_is_honoured(env, capsys):
    lcfg(env, "include_titles: [elixir developer]\n")
    code, out, _ = run_main(capsys)
    assert "Positions: elixir developer" in out


# =========================================================================
# companies
# =========================================================================
def test_empty_local_companies_list_replaces_and_scans_nothing(env, capsys):
    # Decision lock: `companies: []` is a valid (empty) replacement, not a fallback.
    lcomp(env, "companies: []\n")
    code, out, _ = run_main(capsys)
    assert code == 0
    assert "Scanning 0 companies" in out
    assert "companies.yaml + companies.local.yaml" in out
    assert "AcmeGH" not in out


def test_empty_local_companies_list_does_not_wipe_seen_history(env, capsys):
    code, _, _ = run_main(capsys)
    seen_before = scraper.STATE_FILE.read_text()
    assert seen_before.strip() not in ("", "{}")
    lcomp(env, "companies: []\n")
    code, _, _ = run_main(capsys)
    assert code == 0
    assert scraper.STATE_FILE.read_text() == seen_before


def test_companies_null_is_a_clear_error(env, capsys):
    lcomp(env, "companies:\n")
    line = one_line_error(capsys)
    assert "companies.local.yaml" in line and "companies" in line


def test_local_companies_without_the_key_is_an_error_even_if_other_keys_exist(env, capsys):
    lcomp(env, "company: [Zed]\n")
    line = one_line_error(capsys)
    assert "needs a 'companies' list" in line


def test_company_with_numeric_name_is_an_error(env, capsys):
    lcomp(env, "companies:\n  - name: 123\n")
    line = one_line_error(capsys)
    assert "companies[1]" in line


def test_company_name_of_spaces_is_an_error(env, capsys):
    lcomp(env, 'companies:\n  - name: "   "\n')
    assert "companies[1]" in one_line_error(capsys)


def test_company_entry_that_is_a_plain_string_is_an_error(env, capsys):
    lcomp(env, "companies:\n  - GoCardless\n")
    assert "companies[1]" in one_line_error(capsys)


def test_error_points_at_the_right_entry_number(env, capsys):
    lcomp(env, "companies:\n  - name: A\n  - name: B\n  - name: C\n    ats: nope\n")
    line = one_line_error(capsys)
    assert "companies[3]" in line and "(C)" in line and "ats" in line


@pytest.mark.parametrize("ats", ["Greenhouse", "LEVER", "smartrecruiters", "", "null", "~"])
def test_bad_ats_values_are_one_line_errors(env, capsys, ats):
    lcomp(env, f"companies:\n  - name: X\n    ats: {ats}\n    slug: x\n")
    line = one_line_error(capsys)
    assert "ats" in line


@pytest.mark.parametrize("ats", ["greenhouse", "lever", "ashby", "workable"])
def test_each_supported_ats_value_is_accepted(env, ats):
    lcomp(env, f"companies:\n  - name: X\n    ats: {ats}\n    slug: x\n")
    assert load_comp(env)[0]["ats"] == ats


@pytest.mark.parametrize("ats", ["[lever]", "{a: b}"])
def test_unhashable_ats_value_is_a_one_line_error(env, capsys, ats):
    lcomp(env, f"companies:\n  - name: X\n    ats: {ats}\n")
    line = one_line_error(capsys)
    assert "ats" in line


@pytest.mark.parametrize("slug", ["1.5", "yes", "null", "[a]", "{a: b}"])
def test_bad_slug_values_are_one_line_errors(env, capsys, slug):
    lcomp(env, f"companies:\n  - name: X\n    ats: lever\n    slug: {slug}\n")
    line = one_line_error(capsys)
    assert "slug" in line and "(X)" in line


def test_quoted_numeric_slug_keeps_its_leading_zero(env):
    lcomp(env, 'companies:\n  - name: X\n    ats: lever\n    slug: "0123"\n')
    assert load_comp(env)[0]["slug"] == "0123"


def test_plain_decimal_number_slug_asks_for_quotes(env, capsys):
    lcomp(env, "companies:\n  - name: X\n    ats: lever\n    slug: 4242\n")
    line = one_line_error(capsys)
    assert "slug" in line and "(X)" in line and "quotes" in line


def test_unquoted_leading_zero_slug_is_not_silently_changed(env, capsys):
    lcomp(env, "companies:\n  - name: X\n    ats: lever\n    slug: 0123\n")
    try:
        slug = load_comp(env)[0]["slug"]
    except scraper.SettingsError:
        return   # an error is also acceptable
    assert slug == "0123"


def test_single_slugs_value_is_a_list_of_one_and_numbers_in_it_are_errors(env, capsys):
    lcomp(env, "companies:\n  - name: X\n    slugs: foo\n")
    assert load_comp(env)[0]["slugs"] == ["foo"]
    lcomp(env, "companies:\n  - name: X\n    slugs: [123]\n")
    line = one_line_error(capsys)
    assert "slugs" in line and "item 1" in line


def test_local_company_extra_keys_are_kept(env):
    lcomp(env, "companies:\n  - name: X\n    notes: hello\n    backers: Fund A\n")
    c = load_comp(env)[0]
    assert c["notes"] == "hello"
    assert c["backers"] == ["Fund A"]


def test_company_filter_matches_local_list_not_shipped(env, capsys):
    lcomp(env, {"companies": [{"name": "Zed Corp"}]})
    code, out, _ = run_main(capsys, "--company", "acme")
    assert code == 1
    assert "No company matching 'acme'" in out


# =========================================================================
# config values: weights, unknown keys, numbers
# =========================================================================
def test_weights_with_an_unknown_name_is_a_one_line_error_naming_it(env, capsys):
    lcfg(env, "weights: {bogus: 7}\n")
    line = one_line_error(capsys)
    assert "config.local.yaml" in line and "weights" in line and "bogus" in line


def test_a_misspelt_weight_name_is_not_silently_dropped_next_to_valid_ones(env, capsys):
    lcfg(env, "weights: {stack_hit: 3, titel: 5}\n")
    assert "titel" in one_line_error(capsys)


def test_empty_weights_mapping_zeroes_everything(env):
    lcfg(env, "weights: {}\n")
    assert load_cfg(env)["weights"] == dict.fromkeys(ALL_WEIGHTS, 0)


def test_weights_replaced_whole_even_when_given_all_keys(env):
    lcfg(env, {"weights": dict.fromkeys(ALL_WEIGHTS, 1)})
    assert load_cfg(env)["weights"] == dict.fromkeys(ALL_WEIGHTS, 1)


def test_negative_and_fractional_weights_are_accepted(env):
    lcfg(env, "weights: {stack_hit: -2, title: 0.5}\n")
    w = load_cfg(env)["weights"]
    assert w["stack_hit"] == -2 and w["title"] == 0.5


@pytest.mark.parametrize("weights", ["{stack_hit: true}", "{stack_hit: '2'}", "[1, 2]",
                                     "5", "text", "{stack_hit: [1]}", "{stack_hit: null}"])
def test_bad_weights_are_one_line_errors(env, capsys, weights):
    lcfg(env, f"weights: {weights}\n")
    line = one_line_error(capsys)
    assert "weights" in line and "config.local.yaml" in line


def test_shipped_weights_are_zero_filled_too(env, tmp_path):
    (env / "config.yaml").write_text(yaml.safe_dump({**SHIPPED_CFG, "weights": {"title": 9}}))
    w = load_cfg(env)["weights"]
    assert w["title"] == 9 and w["stack_hit"] == 0


@pytest.mark.parametrize("value", ["5", "0", "-3", "2.5"])
def test_numeric_min_score_is_accepted(env, value):
    lcfg(env, f"min_score: {value}\n")
    assert load_cfg(env)["min_score"] == yaml.safe_load(value)


@pytest.mark.parametrize("value", ['"5"', "true", "[5]", "{a: 1}", "''"])
def test_non_numeric_min_score_is_a_one_line_error(env, capsys, value):
    lcfg(env, f"min_score: {value}\n")
    line = one_line_error(capsys)
    assert "min_score" in line


def test_unknown_top_level_keys_are_carried_along_and_harmless(env, capsys):
    # Regression lock: unknown keys (including a typo like `postions`) are accepted silently.
    lcfg(env, "postions: [typo]\nmy_notes: whatever\n")
    cfg = load_cfg(env)
    assert cfg["my_notes"] == "whatever"
    assert cfg["positions"] == SHIPPED_CFG["positions"]   # the typo changed nothing
    code, out, _ = run_main(capsys)
    assert code == 0


def test_non_string_top_level_key_does_not_crash(env, capsys):
    lcfg(env, "1: one\npositions: [elixir]\n")
    code, out, _ = run_main(capsys)
    assert code == 0 and "Positions: elixir" in out


def test_key_set_to_a_new_list_does_not_alias_the_shipped_value(env):
    cfg_a = load_cfg(env)
    cfg_a["stack"].append("mutated")
    assert load_cfg(env)["stack"] == SHIPPED_CFG["stack"]


def test_empty_stack_and_weights_still_run_and_score_zero(env, capsys):
    lcfg(env, "stack: []\nweights: {}\n")
    code, out, _ = run_main(capsys)
    assert code == 0
    jobs, _ = scraper.run(load_comp(env), load_cfg(env), session=FakeSession(), quiet=True)
    assert jobs and all(j.score == 0 for j in jobs)


def test_local_weights_change_scores_but_shipped_weights_do_not_leak(env):
    comps = load_comp(env)
    base, _ = scraper.run(comps, load_cfg(env), session=FakeSession(), quiet=True)
    lcfg(env, "weights: {stack_hit: 100}\n")
    bumped, _ = scraper.run(comps, load_cfg(env), session=FakeSession(), quiet=True)
    by_title = {j.url: j.score for j in base}
    for j in bumped:
        hits = len([x for x in j.matched.split(", ") if x])
        assert j.score == hits * 100, (j.title, j.score, j.matched)
        assert j.url in by_title


# =========================================================================
# The Settings line and error text
# =========================================================================
def test_settings_line_with_spaces_in_paths_shows_only_file_names(env, capsys):
    lcfg(env, {"positions": ["elixir"]})
    lcomp(env, {"companies": [{"name": "AcmeGH"}]})
    code, out, _ = run_main(capsys)
    assert code == 0
    lines = [ln for ln in out.splitlines() if ln.startswith("Settings")]
    assert lines == ["Settings: config.yaml + config.local.yaml, "
                     "companies.yaml + companies.local.yaml"]
    assert "my repo dir" not in lines[0]


def test_errors_name_the_file_not_its_full_path(env, capsys):
    lcfg(env, "stack: 3\n")
    line = one_line_error(capsys)
    assert "my repo dir" not in line and str(env.parent) not in line


def test_named_file_with_spaces_in_its_path_is_listed_by_name(env, tmp_path, capsys):
    folder = tmp_path / "folder with spaces"
    folder.mkdir()
    named = folder / "my settings.yaml"
    named.write_text(yaml.safe_dump(SHIPPED_CFG))
    code, out, _ = run_main(capsys, "--config", str(named))
    assert code == 0
    assert "Settings: my settings.yaml, companies.yaml" in out


def test_settings_line_is_printed_exactly_once(env, capsys):
    lcfg(env, {"positions": ["x"]})
    _, out, _ = run_main(capsys)
    assert out.count("Settings:") == 1


def test_error_in_one_file_does_not_start_a_scan_or_write_output(env, capsys):
    lcfg(env, "stack: 3\n")
    one_line_error(capsys)
    assert not scraper.OUT_DIR.exists()
    assert not scraper.STATE_FILE.exists()


def test_error_text_does_not_echo_the_file_contents(env, capsys):
    lcfg(env, "secret_token_value: [unclosed\n")
    line = one_line_error(capsys)
    assert "secret_token_value" not in line


# =========================================================================
# Working directory and the real script (subprocess; no network is reached)
# =========================================================================
@pytest.fixture
def copy_of_repo(tmp_path):
    """The real scraper.py and shipped files in a folder whose name has spaces."""
    d = tmp_path / "copied repo"
    d.mkdir()
    for name in ("scraper.py", "config.yaml", "companies.yaml"):
        shutil.copy(REPO / name, d / name)
    return d


def run_script(script_dir, cwd, *args):
    return subprocess.run([PYTHON, str(script_dir / "scraper.py"), *args], cwd=cwd,
                          capture_output=True, text=True, timeout=60)


def test_local_files_are_found_next_to_the_script_not_the_working_directory(copy_of_repo,
                                                                            tmp_path):
    (copy_of_repo / "config.local.yaml").write_text("positions: [elixir]\n")
    (copy_of_repo / "companies.local.yaml").write_text("companies:\n  - name: Zed\n")
    elsewhere = tmp_path / "somewhere else"
    elsewhere.mkdir()
    # A decoy in the working directory must not be picked up.
    (elsewhere / "config.local.yaml").write_text("positions: [decoy]\n")
    res = run_script(copy_of_repo, elsewhere, "--company", "no-such-company-xyz")
    assert res.returncode == 1
    assert ("Settings: config.yaml + config.local.yaml, "
            "companies.yaml + companies.local.yaml") in res.stdout
    assert "Positions: elixir" in res.stdout
    assert "decoy" not in res.stdout
    assert "Traceback" not in res.stderr


def test_broken_local_file_gives_one_line_and_exit_1_from_the_real_script(copy_of_repo,
                                                                          tmp_path):
    (copy_of_repo / "config.local.yaml").write_text("positions: [unclosed\n")
    res = run_script(copy_of_repo, tmp_path)
    assert res.returncode == 1
    assert "Traceback" not in res.stderr
    assert len([ln for ln in res.stderr.splitlines() if ln.strip()]) == 1
    assert "config.local.yaml" in res.stderr
    assert not (copy_of_repo / "output").exists()


def test_help_still_works_and_mentions_the_local_files_idea(copy_of_repo, tmp_path):
    res = run_script(copy_of_repo, tmp_path, "--help")
    assert res.returncode == 0
    assert "--config" in res.stdout and "config.local.yaml" in res.stdout


# =========================================================================
# The shipped neutral examples
# =========================================================================
def test_shipped_file_checks_ignore_local_files_that_are_present(tmp_path):
    # The example tests below read the real config.yaml and companies.yaml with use_local=False,
    # or name them with --config / --companies. A person's own local files (which the README
    # tells them to create) must not change that. Shown here on a copy with local files beside it.
    for name in ("config.yaml", "companies.yaml"):
        shutil.copy(REPO / name, tmp_path / name)
    (tmp_path / "config.local.yaml").write_text("positions: [decoy]\nstack: [decoy]\n")
    (tmp_path / "companies.local.yaml").write_text("companies:\n  - name: Decoy\n")
    cfg, files = scraper.load_config(tmp_path / "config.yaml", use_local=False)
    companies, cfiles = scraper.load_companies(tmp_path / "companies.yaml", use_local=False)
    assert files == ["config.yaml"] and cfiles == ["companies.yaml"]
    assert "decoy" not in cfg["positions"] and "decoy" not in cfg["stack"]
    assert all(c["name"] != "Decoy" for c in companies)
    assert cfg == scraper.load_config(REPO / "config.yaml", use_local=False)[0]


def test_shipped_examples_load_with_every_check_passing():
    cfg, files = scraper.load_config(REPO / "config.yaml", use_local=False)
    companies, cfiles = scraper.load_companies(REPO / "companies.yaml", use_local=False)
    assert files == ["config.yaml"] and cfiles == ["companies.yaml"]
    assert scraper.wanted_positions(cfg)
    assert set(cfg["weights"]) >= ALL_WEIGHTS
    assert companies and all(c["name"].strip() for c in companies)


def test_shipped_company_names_are_unique():
    companies, _ = scraper.load_companies(REPO / "companies.yaml", use_local=False)
    names = [c["name"].lower() for c in companies]
    assert len(names) == len(set(names))


def test_shipped_examples_score_without_errors(tmp_path, monkeypatch):
    monkeypatch.setattr(scraper, "STATE_FILE", tmp_path / "seen.json")
    monkeypatch.setattr(scraper, "DISCOVERY_CACHE", tmp_path / "cache.json")
    cfg, _ = scraper.load_config(REPO / "config.yaml", use_local=False)
    jobs, stats = scraper.run([{"name": "AcmeGH"}, {"name": "Acme Ashby"}], cfg,
                              session=FakeSession(), quiet=True)
    assert jobs
    assert all(isinstance(j.score, (int, float)) for j in jobs)
    assert stats["companies_ok"] == 2


def test_shipped_examples_run_through_main_end_to_end_with_fakes(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(scraper, "STATE_FILE", tmp_path / "state" / "seen.json")
    monkeypatch.setattr(scraper, "DISCOVERY_CACHE", tmp_path / "state" / "cache.json")
    monkeypatch.setattr(scraper, "OUT_DIR", tmp_path / "output")
    monkeypatch.setattr(scraper, "make_session", FakeSession)
    monkeypatch.delenv("POSITIONS", raising=False)
    # Shipped files are read, but a local file in the repo root (if any) must not interfere.
    monkeypatch.setattr(scraper, "CONFIG_FILE", REPO / "config.yaml")
    monkeypatch.setattr(scraper, "COMPANIES_FILE", REPO / "companies.yaml")
    code, out, err = run_main(capsys, "--config", str(REPO / "config.yaml"),
                              "--companies", str(REPO / "companies.yaml"),
                              "--company", "gocardless")
    assert code == 0, out + err
    assert "Settings: config.yaml, companies.yaml" in out
    assert (tmp_path / "output" / "report.html").exists()
    assert (tmp_path / "output" / "jobs.csv").exists()


# =========================================================================
# git ignore
# =========================================================================
@pytest.mark.parametrize("name", ["config.local.yaml", "companies.local.yaml"])
def test_git_ignores_each_local_file(name):
    res = subprocess.run(["git", "check-ignore", "-v", name], cwd=REPO,
                         capture_output=True, text=True)
    assert res.returncode == 0, res.stdout + res.stderr
    assert ".gitignore" in res.stdout


@pytest.mark.parametrize("name", ["config.local.yaml", "companies.local.yaml"])
def test_local_files_are_not_tracked(name):
    res = subprocess.run(["git", "ls-files", "--error-unmatch", name], cwd=REPO,
                         capture_output=True, text=True)
    assert res.returncode != 0


def test_shipped_files_are_not_ignored():
    res = subprocess.run(["git", "check-ignore", "config.yaml", "companies.yaml"], cwd=REPO,
                         capture_output=True, text=True)
    assert res.returncode == 1   # 1 = none of the paths is ignored


def test_docker_image_copies_shipped_files_only():
    docker = (REPO / "Dockerfile").read_text()
    assert "config.local.yaml" not in docker and "companies.local.yaml" not in docker
    copy = [ln for ln in docker.splitlines() if ln.startswith("COPY")][0]
    assert "." != copy.split()[1]   # not `COPY . .`, which would bake private files in


# =========================================================================
# After the F1-F5 fixes: new behaviour
# =========================================================================
@pytest.mark.parametrize("slug", ["1.0e+3", "0x1F", "true", "0123", "12", '""', '"  "', "1_000", "1.5"])
def test_slug_that_yaml_reads_as_non_text_asks_for_quotes(env, capsys, slug):
    lcomp(env, f"companies:\n  - name: X\n    ats: lever\n    slug: {slug}\n")
    line = one_line_error(capsys)
    assert "slug" in line and "(X)" in line
    if slug not in ('""', '"  "'):
        assert "quotes" in line


@pytest.mark.parametrize("slug", ["1e3", "0o17", '"1e3"', '"0x1F"', '"0123"', "'true'", "plain-slug"])
def test_quoted_or_plain_text_slug_is_kept_exactly(env, slug):
    lcomp(env, f"companies:\n  - name: X\n    ats: lever\n    slug: {slug}\n")
    assert load_comp(env)[0]["slug"] == yaml.safe_load(slug)


def test_slug_error_also_applies_to_the_shipped_companies_file(env, capsys):
    (env / "companies.yaml").write_text("companies:\n  - name: X\n    slug: 0123\n")
    line = one_line_error(capsys)
    assert "companies.yaml" in line and "slug" in line


def test_unhashable_ats_error_names_the_company(env, capsys):
    lcomp(env, "companies:\n  - name: Zed\n    ats: [lever]\n")
    line = one_line_error(capsys)
    assert "(Zed)" in line and "ats" in line


@pytest.mark.parametrize("value", [".nan", ".inf", "-.inf", ".NaN"])
def test_min_score_rejects_nan_and_infinity(env, capsys, value):
    lcfg(env, f"min_score: {value}\n")
    assert "min_score" in one_line_error(capsys)


@pytest.mark.parametrize("value", [".nan", ".inf", "-.inf"])
def test_weights_reject_nan_and_infinity(env, capsys, value):
    lcfg(env, f"weights: {{stack_hit: 1, title: {value}}}\n")
    line = one_line_error(capsys)
    assert "weights" in line and "config.local.yaml" in line


def test_nan_in_the_shipped_file_is_rejected_too(env, capsys):
    shipped = {k: v for k, v in SHIPPED_CFG.items() if k != "min_score"}
    (env / "config.yaml").write_text(yaml.safe_dump(shipped) + "min_score: .nan\n")
    line = one_line_error(capsys)
    assert "config.yaml" in line and "min_score" in line


def test_huge_finite_numbers_are_still_fine(env):
    lcfg(env, "min_score: 1.0e+300\nweights: {stack_hit: 1.0e+300}\n")
    assert load_cfg(env)["min_score"] == 1e300


# ---- named --config is laid over the shipped config.yaml -------------------
def named_config(tmp_path, content, name="mine.yaml"):
    path = tmp_path / name
    path.write_text(content if isinstance(content, str) else yaml.safe_dump(content))
    return path


def test_named_config_with_some_keys_falls_back_to_shipped_for_the_rest(env, tmp_path, capsys):
    named = named_config(tmp_path, {"positions": ["elixir"], "stack": ["scala"]})
    code, out, _ = run_main(capsys, "--config", str(named))
    assert code == 0
    assert "Positions: elixir" in out
    cfg, files = scraper.load_config(named, use_local=False, base=env / "config.yaml")
    assert cfg["stack"] == ["scala"]                              # named wins
    assert cfg["exclude_titles"] == SHIPPED_CFG["exclude_titles"]   # shipped fills the gap
    assert cfg["weights"] == SHIPPED_CFG["weights"]
    assert files == ["config.yaml", "mine.yaml"]


def test_named_config_weights_replace_whole_not_deep_merged(env, tmp_path):
    named = named_config(tmp_path, {"weights": {"stack_hit": 9}})
    cfg, _ = scraper.load_config(named, use_local=False, base=env / "config.yaml")
    assert cfg["weights"] == {**dict.fromkeys(ALL_WEIGHTS, 0), "stack_hit": 9}


def test_named_config_does_not_add_the_sibling_local_file(env, tmp_path, capsys):
    named = named_config(tmp_path, {"positions": ["elixir"]})
    (tmp_path / "mine.local.yaml").write_text("positions: [sibling]\n")
    lcfg(env, {"positions": ["shipped-local"]})   # beside config.yaml: must not be added either
    code, out, _ = run_main(capsys, "--config", str(named))
    assert code == 0
    assert "Positions: elixir" in out
    assert "sibling" not in out and "shipped-local" not in out
    assert "config.local.yaml" not in out


def test_named_config_that_is_invalid_yaml_is_a_one_line_error(env, tmp_path, capsys):
    named = named_config(tmp_path, "positions: [unclosed\n")
    line = one_line_error(capsys, "--config", str(named))
    assert "mine.yaml" in line and "not valid YAML" in line


def test_named_config_with_a_bad_value_names_the_named_file(env, tmp_path, capsys):
    named = named_config(tmp_path, "min_score: high\n")
    line = one_line_error(capsys, "--config", str(named))
    assert "mine.yaml" in line and "min_score" in line


def test_named_config_that_is_a_list_is_a_one_line_error(env, tmp_path, capsys):
    named = named_config(tmp_path, "- a\n- b\n")
    assert "mine.yaml" in one_line_error(capsys, "--config", str(named))


def test_named_config_with_a_broken_shipped_base_names_the_shipped_file(env, tmp_path, capsys):
    (env / "config.yaml").write_text("positions: [unclosed\n")
    named = named_config(tmp_path, {"positions": ["elixir"]})
    line = one_line_error(capsys, "--config", str(named))
    assert "config.yaml" in line and "mine.yaml" not in line


def test_empty_named_config_runs_on_the_shipped_settings_and_says_so(env, tmp_path, capsys):
    named = named_config(tmp_path, "# nothing\n", name="empty.yaml")
    code, out, _ = run_main(capsys, "--config", str(named))
    assert code == 0
    assert "Settings: config.yaml + empty.yaml (empty, ignored), companies.yaml" in out
    assert "Positions: engineer, developer" in out


def test_named_config_naming_the_shipped_file_itself_is_fine(env, capsys):
    code, out, _ = run_main(capsys, "--config", str(env / "config.yaml"))
    assert code == 0
    assert "Positions: engineer, developer" in out


def test_named_config_beats_positions_env_only_in_the_right_order(env, tmp_path, monkeypatch,
                                                                    capsys):
    named = named_config(tmp_path, {"positions": ["from-file"]})
    monkeypatch.setenv("POSITIONS", "from-env")
    code, out, _ = run_main(capsys, "--config", str(named))
    assert "Positions: from-env" in out
    code, out, _ = run_main(capsys, "--config", str(named), "--positions", "from-flag")
    assert "Positions: from-flag" in out


def test_named_config_with_only_include_titles_sets_positions(env, tmp_path, capsys):
    named = named_config(tmp_path, {"include_titles": ["legacy role"]})
    code, out, _ = run_main(capsys, "--config", str(named))
    assert code == 0
    assert "Positions: legacy role" in out


def test_named_partial_config_scores_with_shipped_weights(env, tmp_path):
    named = named_config(tmp_path, {"positions": ["engineer"]})
    cfg, _ = scraper.load_config(named, use_local=False, base=env / "config.yaml")
    jobs, _ = scraper.run(load_comp(env), cfg, session=FakeSession(), quiet=True)
    assert jobs and any(j.score > 0 for j in jobs)


# ---- legacy include_titles (F3) -------------------------------------------
def test_local_include_titles_replaces_shipped_positions(env, capsys):
    # The shipped file has `positions`; a local include_titles (old name) still wins over it.
    lcfg(env, "include_titles: [legacy role]\n")
    code, out, _ = run_main(capsys)
    assert "Positions: legacy role" in out
    assert load_cfg(env)["positions"] == ["legacy role"]


def test_positions_wins_over_include_titles_in_the_same_local_file(env):
    lcfg(env, "include_titles: [old]\npositions: [new]\n")
    assert scraper.wanted_positions(load_cfg(env)) == ["new"]


def test_positions_wins_over_include_titles_even_when_positions_is_empty(env):
    lcfg(env, "include_titles: [old]\npositions: []\n")
    cfg = load_cfg(env)
    assert cfg["positions"] == []


def test_include_titles_in_the_shipped_file_is_read_as_positions(env):
    shipped = {k: v for k, v in SHIPPED_CFG.items() if k != "positions"}
    (env / "config.yaml").write_text(yaml.safe_dump({**shipped, "include_titles": ["Old, Names"]}))
    assert scraper.wanted_positions(load_cfg(env)) == ["old", "names"]


def test_local_positions_beats_shipped_include_titles(env):
    shipped = {k: v for k, v in SHIPPED_CFG.items() if k != "positions"}
    (env / "config.yaml").write_text(yaml.safe_dump({**shipped, "include_titles": ["old"]}))
    lcfg(env, {"positions": ["new"]})
    assert scraper.wanted_positions(load_cfg(env)) == ["new"]


def test_local_include_titles_beats_shipped_include_titles(env):
    shipped = {k: v for k, v in SHIPPED_CFG.items() if k != "positions"}
    (env / "config.yaml").write_text(yaml.safe_dump({**shipped, "include_titles": ["old"]}))
    lcfg(env, {"include_titles": ["newer"]})
    assert scraper.wanted_positions(load_cfg(env)) == ["newer"]


def test_include_titles_single_value_in_local_file_is_a_list_of_one(env):
    lcfg(env, "include_titles: elixir\n")
    assert scraper.wanted_positions(load_cfg(env)) == ["elixir"]


def test_include_titles_with_a_bad_item_is_an_error(env, capsys):
    lcfg(env, "include_titles: [5]\n")
    line = one_line_error(capsys)
    assert "include_titles" in line and "config.local.yaml" in line


def test_empty_local_include_titles_gives_no_positions_and_exit_1(env, capsys):
    lcfg(env, "include_titles: []\n")
    code, out, _ = run_main(capsys)
    assert code == 1 and "No positions set" in out


# ---- RecursionError (F1) --------------------------------------------------
def test_deep_nesting_in_companies_file_is_a_one_line_error(env, capsys):
    lcomp(env, "companies: " + "[" * 5000 + "]" * 5000 + "\n")
    line = one_line_error(capsys)
    assert "companies.local.yaml" in line and "nested too deeply" in line


def test_deep_nesting_in_the_shipped_file_names_that_file(env, capsys):
    (env / "config.yaml").write_text("x: " + "[" * 5000 + "]" * 5000 + "\n")
    line = one_line_error(capsys)
    assert "config.yaml" in line and "nested too deeply" in line


def test_deep_nesting_in_a_named_config_names_it(env, tmp_path, capsys):
    named = named_config(tmp_path, "x: " + "{a: " * 3000 + "1" + "}" * 3000 + "\n")
    line = one_line_error(capsys, "--config", str(named))
    assert "mine.yaml" in line


def test_moderately_nested_yaml_still_loads(env):
    lcfg(env, "extra: " + "[" * 50 + "]" * 50 + "\npositions: [ok]\n")
    assert load_cfg(env)["positions"] == ["ok"]
