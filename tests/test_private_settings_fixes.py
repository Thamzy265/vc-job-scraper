"""M1-3 tester findings F1-F5 and the info items: regression tests."""
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import scraper  # noqa: E402
from test_private_settings import (SHIPPED_CFG, env, error_line,  # noqa: E402,F401
                                   local_companies, local_config)


def slug_company(slug_yaml):
    return f"companies:\n  - name: X\n    ats: lever\n    slug: {slug_yaml}\n"


# ---- F5: a slug must be text ---------------------------------------------
@pytest.mark.parametrize("slug", ["0123", "4242", "1.5"])
def test_number_slug_is_an_error_that_asks_for_quotes(env, capsys, slug):
    local_companies(env, slug_company(slug))
    line = error_line(capsys)
    assert "companies.local.yaml" in line and "'slug'" in line and "(X)" in line
    assert "quotes" in line


def test_empty_slug_is_an_error(env, capsys):
    local_companies(env, slug_company('""'))
    assert "'slug'" in error_line(capsys)


def test_quoted_slug_is_kept_as_written(env):
    local_companies(env, slug_company('"0123"'))
    companies, _ = scraper.load_companies(env / "companies.yaml")
    assert companies[0]["slug"] == "0123"


# ---- F2: a named config file is layered over the shipped config.yaml -------
def test_named_partial_config_falls_back_to_shipped_values(env, tmp_path, capsys):
    named = tmp_path / "mine.yaml"
    named.write_text("positions: [backend]\n")
    cfg, files = scraper.load_config(named, use_local=False, base=env / "config.yaml")
    assert cfg["positions"] == ["backend"]
    assert cfg["stack"] == SHIPPED_CFG["stack"] and cfg["weights"] == SHIPPED_CFG["weights"]
    assert files == ["config.yaml", "mine.yaml"]
    assert scraper.main(["--config", str(named)]) == 0
    out = capsys.readouterr().out
    assert "Settings: config.yaml + mine.yaml, companies.yaml" in out
    assert "Positions: backend" in out


def test_named_config_ignores_the_local_file_beside_the_shipped_one(env, tmp_path):
    local_config(env, {"stack": ["from-local"]})
    named = tmp_path / "mine.yaml"
    named.write_text("positions: [backend]\n")
    cfg, _ = scraper.load_config(named, use_local=False, base=env / "config.yaml")
    assert cfg["stack"] == SHIPPED_CFG["stack"]


def test_named_empty_config_is_the_shipped_config(env, tmp_path, capsys):
    named = tmp_path / "empty.yaml"
    named.write_text("")
    assert scraper.main(["--config", str(named)]) == 0
    out = capsys.readouterr().out
    assert "Settings: config.yaml + empty.yaml (empty, ignored), companies.yaml" in out
    assert "Positions: engineer, developer" in out


def test_named_config_that_is_the_shipped_file_is_not_listed_twice(env):
    _, files = scraper.load_config(env / "config.yaml", use_local=False, base=env / "config.yaml")
    assert files == ["config.yaml"]


def test_named_config_errors_name_the_named_file(env, tmp_path, capsys):
    named = tmp_path / "mine.yaml"
    named.write_text("stack: 5\n")
    assert "mine.yaml" in error_line(capsys, "--config", str(named))


# ---- F4: ats of the wrong type --------------------------------------------
@pytest.mark.parametrize("ats", ["[lever]", "{a: b}", "5"])
def test_ats_of_the_wrong_type_is_a_one_line_error(env, capsys, ats):
    local_companies(env, f"companies:\n  - name: X\n    ats: {ats}\n    slug: x\n")
    line = error_line(capsys)
    assert "'ats'" in line and "(X)" in line


# ---- F1: absurdly deep nesting ----------------------------------------------
def test_deep_nesting_is_a_one_line_error(env, capsys):
    local_config(env, "positions: " + "[" * 5000 + "]" * 5000 + "\n")
    assert "config.local.yaml" in error_line(capsys)


# ---- F3: the old include_titles key still works in a local file ----------------
def test_include_titles_in_local_file_becomes_positions(env, capsys):
    local_config(env, {"include_titles": ["mobile developer"]})
    cfg, _ = scraper.load_config(env / "config.yaml")
    assert cfg["positions"] == ["mobile developer"]
    scraper.main([])
    assert "Positions: mobile developer" in capsys.readouterr().out


def test_positions_beats_include_titles_in_the_same_file(env):
    local_config(env, {"include_titles": ["old"], "positions": ["new"]})
    cfg, _ = scraper.load_config(env / "config.yaml")
    assert cfg["positions"] == ["new"]


# ---- info: NaN and infinity -----------------------------------------------------
@pytest.mark.parametrize("value", [".nan", ".inf", "-.inf"])
def test_min_score_must_be_a_finite_number(env, capsys, value):
    local_config(env, f"min_score: {value}\n")
    assert "'min_score'" in error_line(capsys)


def test_weights_must_be_finite_numbers(env, capsys):
    local_config(env, "weights: {remote: .inf}\n")
    assert "'weights'" in error_line(capsys)
