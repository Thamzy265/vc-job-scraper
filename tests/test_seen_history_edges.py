"""M1-6 (tester): edge cases and failure paths for the 'seen' history and the state files.
Fixtures come from tests/test_scraper.py (FakeSession, COMPANIES): four matching roles in total."""
import json
import os
import stat
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import scraper  # noqa: E402
from test_scraper import COMPANIES, FakeSession  # noqa: E402

CFG = yaml.safe_load((Path(scraper.ROOT) / "config.yaml").read_text())


@pytest.fixture(autouse=True)
def state(tmp_path, monkeypatch):
    monkeypatch.setattr(scraper, "STATE_FILE", tmp_path / "state" / "seen.json")
    monkeypatch.setattr(scraper, "DISCOVERY_CACHE", tmp_path / "state" / "cache.json")
    monkeypatch.setattr(scraper, "OUT_DIR", tmp_path / "output")
    return tmp_path


def cli(monkeypatch, tmp_path, *extra, cfg=None):
    cfgp, comp = tmp_path / "config.yaml", tmp_path / "companies.yaml"
    cfgp.write_text(yaml.safe_dump(cfg or CFG))
    comp.write_text(yaml.safe_dump({"companies": COMPANIES}))
    monkeypatch.setattr(scraper, "make_session", FakeSession)
    return scraper.main(["--config", str(cfgp), "--companies", str(comp)] + list(extra))


def put(path, raw):
    path.parent.mkdir(exist_ok=True)
    if isinstance(raw, bytes):
        path.write_bytes(raw)
    else:
        path.write_text(raw)


def run_and_save(*args, **kw):
    """run() never saves; save the way main() does, after the run."""
    jobs, stats = scraper.run(*args, **kw)
    if stats["seen"] is not None:
        scraper.save_seen(stats["seen"])
    return jobs, stats


def no_tmp():
    return [p.name for p in scraper.STATE_FILE.parent.glob("*.tmp")]


# ---- damaged / odd state files -------------------------------------------
@pytest.mark.parametrize("raw", [
    "", "   \n\t ", b"\xff\xfe\x00bad", b"\xc3\x28", "{", '{"a": ', "[]", "[1, 2]", "null",
    "true", "42", '"text"', "{'single': 'quotes'}", "NaN", '{"a": 1} trailing',
], ids=repr)
def test_odd_file_contents_warn_once_naming_file_and_start_fresh(state, capsys, raw):
    put(scraper.STATE_FILE, raw)
    assert scraper.load_seen() == {}
    err = capsys.readouterr().err
    assert err.count("seen.json") == 1 and err.count("Warning") == 1


def test_directory_in_place_of_state_file_raises_unreadable(state, capsys):
    # R1a: an unreadable file is not "damaged": loading raises and main() stops (was: warn, {})
    scraper.STATE_FILE.mkdir(parents=True)
    with pytest.raises(scraper.StateFileUnreadable) as exc:
        scraper.load_seen()
    assert "seen.json" in str(exc.value)


@pytest.mark.skipif(os.getuid() == 0, reason="root ignores file permissions")
def test_unreadable_state_file_raises_unreadable(state, capsys):
    put(scraper.STATE_FILE, "{}")
    scraper.STATE_FILE.chmod(0)
    try:   # R1a: raises instead of warning and starting fresh
        with pytest.raises(scraper.StateFileUnreadable) as exc:
            scraper.load_seen()
        assert "seen.json" in str(exc.value)
    finally:
        scraper.STATE_FILE.chmod(0o600)


def test_deeply_nested_json_is_a_damaged_file_not_a_crash(state, capsys):
    put(scraper.STATE_FILE, "[" * 200000)
    assert scraper.load_seen() == {}
    assert "seen.json" in capsys.readouterr().err


def test_non_string_values_and_extra_keys_do_not_crash_a_run(state):
    put(scraper.STATE_FILE, json.dumps({"x|y|z": None, "a": 5, "b": [1], "c": {"d": 1}}))
    jobs, stats = run_and_save(COMPANIES, CFG, session=FakeSession(), quiet=True)
    assert stats["new"] == 4
    saved = json.loads(scraper.STATE_FILE.read_text())
    assert saved["a"] == 5 and saved["x|y|z"] is None and len(saved) == 8


def test_existing_entries_keep_their_original_first_seen_date(state):
    run_and_save(COMPANIES, CFG, session=FakeSession(), quiet=True)
    data = json.loads(scraper.STATE_FILE.read_text())
    old = {k: "2001-01-01" for k in data}
    scraper.STATE_FILE.write_text(json.dumps(old))
    run_and_save(COMPANIES, CFG, session=FakeSession(), quiet=True)
    assert json.loads(scraper.STATE_FILE.read_text()) == old


def test_history_keys_are_stable_across_runs(state, monkeypatch):
    cli(monkeypatch, state)
    first = set(json.loads(scraper.STATE_FILE.read_text()))
    cli(monkeypatch, state)
    assert set(json.loads(scraper.STATE_FILE.read_text())) == first


def test_very_large_history_is_kept_and_round_trips(state, monkeypatch, capsys):
    big = {f"c{i}|t{i}|https://x/{i}": "2026-01-01" for i in range(50000)}
    put(scraper.STATE_FILE, json.dumps(big))
    assert cli(monkeypatch, state) == 0
    saved = json.loads(scraper.STATE_FILE.read_text())
    assert len(saved) == 50004 and all(saved[k] == "2026-01-01" for k in list(big)[:100])
    assert "(4 new)" in capsys.readouterr().out


# ---- damaged file survives until replaced --------------------------------
def test_damaged_history_is_not_deleted_when_the_reports_fail(state, monkeypatch):
    put(scraper.STATE_FILE, "garbage{")
    monkeypatch.setattr(scraper, "write_html", lambda *a, **k: (_ for _ in ()).throw(OSError("x")))
    assert cli(monkeypatch, state) == 1   # one line, no traceback (M1-9 Q-1)
    assert scraper.STATE_FILE.read_text() == "garbage{"


def test_damaged_history_survives_a_failed_replace(state, monkeypatch):
    put(scraper.STATE_FILE, "garbage{")

    def boom(*a):
        raise OSError("replace failed")
    monkeypatch.setattr(scraper.os, "replace", boom)
    with pytest.raises(OSError):
        scraper.save_seen({"a": "b"})
    assert scraper.STATE_FILE.read_text() == "garbage{" and no_tmp() == []


def test_damaged_files_are_replaced_by_valid_json_after_a_cli_run(state, monkeypatch, capsys):
    put(scraper.STATE_FILE, "nope")
    put(scraper.DISCOVERY_CACHE, "[1]")
    assert cli(monkeypatch, state) == 0
    assert len(json.loads(scraper.STATE_FILE.read_text())) == 4
    assert isinstance(json.loads(scraper.DISCOVERY_CACHE.read_text()), dict)
    err = capsys.readouterr().err
    assert err.count("seen.json") == 1 and err.count("cache.json") == 1
    capsys.readouterr()
    cli(monkeypatch, state)
    assert capsys.readouterr().err == ""


# ---- leftover temp files --------------------------------------------------
def test_leftover_tmp_files_are_not_read_as_state_and_survive(state, monkeypatch, capsys):
    scraper.STATE_FILE.parent.mkdir()
    stale = scraper.STATE_FILE.parent / "seen.json.abc123.tmp"
    stale.write_text(json.dumps({"stale|role|http://x": "2020-01-01"}))
    assert cli(monkeypatch, state) == 0
    assert "(4 new)" in capsys.readouterr().out
    assert "stale|role|http://x" not in json.loads(scraper.STATE_FILE.read_text())


def test_repeated_saves_leave_no_temp_files(state):
    for i in range(5):
        scraper.save_seen({str(i): "x"})
        scraper.save_cache({str(i): "x"})
    assert no_tmp() == []
    assert sorted(p.name for p in scraper.STATE_FILE.parent.iterdir()) == ["cache.json", "seen.json"]


# ---- save failures --------------------------------------------------------
@pytest.mark.parametrize("exc", [OSError("disk full"), KeyboardInterrupt(), MemoryError()])
def test_save_seen_failing_after_reports_keeps_old_history_and_leaves_no_temp(state, monkeypatch, exc):
    put(scraper.STATE_FILE, json.dumps({"old": "2026-01-01"}))
    raw = scraper.STATE_FILE.read_text()

    real = os.replace

    def boom(src, dst):
        if Path(dst).name == "seen.json":
            raise exc
        real(src, dst)
    monkeypatch.setattr(scraper.os, "replace", boom)
    with pytest.raises(type(exc)):
        cli(monkeypatch, state)
    assert (scraper.OUT_DIR / "report.html").exists() and (scraper.OUT_DIR / "jobs.csv").exists()
    assert scraper.STATE_FILE.read_text() == raw and no_tmp() == []


def test_save_seen_failing_on_a_first_run_leaves_history_absent(state, monkeypatch):
    real = os.replace
    monkeypatch.setattr(scraper.os, "replace",
                        lambda src, dst: (_ for _ in ()).throw(OSError("x"))
                        if Path(dst).name == "seen.json" else real(src, dst))
    with pytest.raises(OSError):
        cli(monkeypatch, state)
    assert not scraper.STATE_FILE.exists() and no_tmp() == []


def test_serialisation_failure_leaves_old_file_and_no_temp(state):
    put(scraper.STATE_FILE, '{"keep": "me"}')
    with pytest.raises(TypeError):
        scraper.save_seen({"bad": object()})
    assert scraper.STATE_FILE.read_text() == '{"keep": "me"}' and no_tmp() == []


@pytest.mark.parametrize("exc", [KeyboardInterrupt(), SystemExit(1)])
def test_interrupt_during_a_report_write_records_nothing(state, monkeypatch, exc):
    put(scraper.STATE_FILE, json.dumps({"old": "x"}))

    def boom(*a, **k):
        raise exc
    monkeypatch.setattr(scraper, "write_html", boom)
    with pytest.raises(type(exc)):
        cli(monkeypatch, state)
    assert json.loads(scraper.STATE_FILE.read_text()) == {"old": "x"} and no_tmp() == []


def test_reports_directory_blocked_by_a_file_records_nothing(state, monkeypatch):
    scraper.OUT_DIR.write_text("i am a file, not a directory")
    assert cli(monkeypatch, state) == 1   # R5: the start-up folder check stops it with one line
    assert not scraper.STATE_FILE.exists()


@pytest.mark.skipif(os.getuid() == 0, reason="root ignores directory permissions")
def test_unwritable_reports_directory_records_nothing(state, monkeypatch):
    scraper.OUT_DIR.mkdir()
    scraper.OUT_DIR.chmod(stat.S_IRUSR | stat.S_IXUSR)
    try:
        assert cli(monkeypatch, state) == 1   # R5: the start-up folder check stops it with one line
    finally:
        scraper.OUT_DIR.chmod(0o700)
    assert not scraper.STATE_FILE.exists()


@pytest.mark.skipif(os.getuid() == 0, reason="root ignores directory permissions")
def test_read_only_state_dir_keeps_old_history_and_leaves_no_temp(state, monkeypatch):
    put(scraper.STATE_FILE, json.dumps({"old": "x"}))
    scraper.STATE_FILE.parent.chmod(stat.S_IRUSR | stat.S_IXUSR)
    try:
        with pytest.raises(OSError):
            scraper.save_seen({"new": "y"})
        assert json.loads(scraper.STATE_FILE.read_text()) == {"old": "x"}
        assert no_tmp() == []
    finally:
        scraper.STATE_FILE.parent.chmod(0o700)


def test_state_path_whose_parent_is_a_file_raises_and_creates_nothing(state):
    scraper.STATE_FILE.parent.write_text("a file")
    with pytest.raises(OSError):
        scraper.save_seen({"a": "b"})
    assert scraper.STATE_FILE.parent.read_text() == "a file"


def test_cache_replace_failing_inside_run_never_touches_the_history(state, monkeypatch):
    put(scraper.STATE_FILE, json.dumps({"old": "x"}))
    real = os.replace
    monkeypatch.setattr(scraper.os, "replace",
                        lambda src, dst: (_ for _ in ()).throw(OSError("x"))
                        if Path(dst).name == "cache.json" else real(src, dst))
    with pytest.raises(OSError):
        scraper.run(COMPANIES, CFG, session=FakeSession(), quiet=True)
    assert json.loads(scraper.STATE_FILE.read_text()) == {"old": "x"} and no_tmp() == []
    assert not scraper.DISCOVERY_CACHE.exists()


# ---- --all, --company, --positions ---------------------------------------
def test_all_run_with_a_damaged_history_leaves_it_alone(state, monkeypatch):
    put(scraper.STATE_FILE, "damaged")
    assert cli(monkeypatch, state, "--all") == 0
    assert scraper.STATE_FILE.read_text() == "damaged"


def test_all_run_stats_seen_is_none_and_is_not_written_to_reports(state, monkeypatch):
    cli(monkeypatch, state, "--all")
    assert not scraper.STATE_FILE.exists()
    jobs, stats = scraper.run(COMPANIES, CFG, apply_filters=False, session=FakeSession(), quiet=True)
    assert stats["seen"] is None


def test_all_with_company_changes_nothing(state, monkeypatch):
    put(scraper.STATE_FILE, json.dumps({"old": "x"}))
    assert cli(monkeypatch, state, "--all", "--company", "Lever") == 0
    assert json.loads(scraper.STATE_FILE.read_text()) == {"old": "x"}


def test_company_matching_nothing_returns_1_and_writes_no_state_or_reports(state, monkeypatch, capsys):
    assert cli(monkeypatch, state, "--company", "zzz-nobody") == 1
    assert not scraper.STATE_FILE.exists() and not scraper.OUT_DIR.exists()
    assert "zzz-nobody" in capsys.readouterr().out


def test_company_run_then_full_run_marks_only_the_other_companies_new(state, monkeypatch, capsys):
    cli(monkeypatch, state, "--company", "Lever")
    first = set(json.loads(scraper.STATE_FILE.read_text()))
    assert len(first) == 1 and all("acme lever" in k for k in first)
    capsys.readouterr()
    cli(monkeypatch, state)
    assert "(3 new)" in capsys.readouterr().out
    assert len(json.loads(scraper.STATE_FILE.read_text())) == 4


def test_company_run_is_case_insensitive_and_keeps_unrelated_entries(state, monkeypatch):
    put(scraper.STATE_FILE, json.dumps({"other|role|http://o": "2020-02-02"}))
    cli(monkeypatch, state, "--company", "ACME LEVER")
    saved = json.loads(scraper.STATE_FILE.read_text())
    assert saved["other|role|http://o"] == "2020-02-02" and len(saved) == 2


def test_positions_override_then_normal_run_marks_the_rest_new(state, monkeypatch, capsys):
    assert cli(monkeypatch, state, "--positions", "platform engineer") == 0
    first = json.loads(scraper.STATE_FILE.read_text())
    assert len(first) == 1 and "platform" in next(iter(first))
    capsys.readouterr()
    cli(monkeypatch, state)
    assert "(3 new)" in capsys.readouterr().out


def test_run_with_zero_matches_writes_an_empty_history_and_still_succeeds(state, monkeypatch, capsys):
    # Behaviour as built (see the question in the report): an empty seen.json is created.
    assert cli(monkeypatch, state, "--positions", "zzzz-no-such-role") == 0
    assert json.loads(scraper.STATE_FILE.read_text()) == {}
    assert "(0 new)" in capsys.readouterr().out


def test_zero_match_run_keeps_the_existing_history(state, monkeypatch):
    put(scraper.STATE_FILE, json.dumps({"old": "x"}))
    cli(monkeypatch, state, "--positions", "zzzz-no-such-role")
    assert json.loads(scraper.STATE_FILE.read_text()) == {"old": "x"}


# ---- run() contract -------------------------------------------------------
def test_run_does_not_create_the_state_dir(state):
    scraper.run(COMPANIES, CFG, session=FakeSession(), quiet=True)
    assert not scraper.STATE_FILE.exists()


def test_run_default_never_saves_history_and_caller_saves_it(state):
    # R2: was "run() default still saves history for library callers"
    _, stats = scraper.run(COMPANIES, CFG, session=FakeSession(), quiet=True)
    assert not scraper.STATE_FILE.exists()
    scraper.save_seen(stats["seen"])
    assert len(json.loads(scraper.STATE_FILE.read_text())) == 4


def test_stats_seen_is_not_leaked_into_the_reports(state, monkeypatch):
    cli(monkeypatch, state)
    html = (scraper.OUT_DIR / "report.html").read_text()
    csv = (scraper.OUT_DIR / "jobs.csv").read_text()
    for key in json.loads(scraper.STATE_FILE.read_text()):
        assert key not in html and key not in csv
    assert "seen" not in csv.splitlines()[0].lower()


def test_mutating_stats_seen_after_run_does_not_change_the_saved_file(state):
    _, stats = run_and_save(COMPANIES, CFG, session=FakeSession(), quiet=True)
    saved = scraper.STATE_FILE.read_text()
    stats["seen"]["injected"] = "x"
    assert scraper.STATE_FILE.read_text() == saved


def test_failed_run_then_retry_after_report_failure_flags_roles_new_again(state, monkeypatch, capsys):
    real = scraper.write_csv
    monkeypatch.setattr(scraper, "write_csv", lambda *a, **k: (_ for _ in ()).throw(OSError("x")))
    assert cli(monkeypatch, state) == 1   # one line, no traceback (M1-9 Q-1)
    monkeypatch.setattr(scraper, "write_csv", real)
    capsys.readouterr()
    cli(monkeypatch, state)
    assert "(4 new)" in capsys.readouterr().out


# ---- the discovery cache is unchanged in behaviour -----------------------
def test_cache_is_saved_when_discovery_adds_entries_and_not_rewritten_otherwise(state, monkeypatch):
    scraper.run(COMPANIES, CFG, session=FakeSession(), quiet=True)
    assert scraper.DISCOVERY_CACHE.exists()
    before = scraper.DISCOVERY_CACHE.stat().st_mtime_ns
    calls = []
    real = scraper.save_cache
    monkeypatch.setattr(scraper, "save_cache", lambda c: (calls.append(1), real(c)))
    scraper.run(COMPANIES, CFG, session=FakeSession(), quiet=True)
    assert calls == [] and scraper.DISCOVERY_CACHE.stat().st_mtime_ns == before


def test_cache_with_a_non_object_json_is_replaced_after_discovery(state):
    put(scraper.DISCOVERY_CACHE, "[]")
    scraper.run(COMPANIES, CFG, session=FakeSession(), quiet=True)
    assert isinstance(json.loads(scraper.DISCOVERY_CACHE.read_text()), dict)


def test_cache_save_is_written_even_for_an_all_run(state, monkeypatch):
    cli(monkeypatch, state, "--all")
    assert scraper.DISCOVERY_CACHE.exists() and not scraper.STATE_FILE.exists()
