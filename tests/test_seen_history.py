"""M1-6: the 'seen' history is saved after the reports; state files are written safely."""
import json
import os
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


def write_config(tmp_path):
    cfg, comp = tmp_path / "config.yaml", tmp_path / "companies.yaml"
    cfg.write_text(yaml.safe_dump(CFG))
    comp.write_text(yaml.safe_dump({"companies": COMPANIES}))
    return ["--config", str(cfg), "--companies", str(comp)]


def run_and_save(*args, **kw):
    """run() never saves; save the way main() does, after the run."""
    jobs, stats = scraper.run(*args, **kw)
    if stats["seen"] is not None:
        scraper.save_seen(stats["seen"])
    return jobs, stats


def cli(monkeypatch, tmp_path, *extra):
    monkeypatch.setattr(scraper, "make_session", FakeSession)
    return scraper.main(write_config(tmp_path) + list(extra))


# ---- 1. history written only after both reports -------------------------
@pytest.mark.parametrize("failing", ["write_csv", "write_html"])
def test_failed_report_leaves_history_absent(state, monkeypatch, failing):
    def boom(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(scraper, failing, boom)
    assert cli(monkeypatch, state) == 1   # one line, no traceback (M1-9 Q-1)
    assert not scraper.STATE_FILE.exists()


@pytest.mark.parametrize("failing", ["write_csv", "write_html"])
def test_failed_report_leaves_history_unchanged_and_roles_still_new(state, monkeypatch, failing):
    scraper.STATE_FILE.parent.mkdir()
    raw = json.dumps({"old|key": "2026-01-01"})
    scraper.STATE_FILE.write_text(raw)
    real = getattr(scraper, failing)
    monkeypatch.setattr(scraper, failing, lambda *a, **k: (_ for _ in ()).throw(OSError("x")))
    assert cli(monkeypatch, state) == 1   # one line, no traceback (M1-9 Q-1)
    assert scraper.STATE_FILE.read_text() == raw
    monkeypatch.setattr(scraper, failing, real)
    jobs, stats = scraper.run(COMPANIES, CFG, session=FakeSession(), quiet=True)
    assert stats["new"] == 4


def test_successful_command_line_run_then_next_run_marks_nothing_new(state, monkeypatch, capsys):
    assert cli(monkeypatch, state) == 0
    assert "(4 new)" in capsys.readouterr().out
    assert len(json.loads(scraper.STATE_FILE.read_text())) == 4
    assert cli(monkeypatch, state) == 0
    assert "(0 new)" in capsys.readouterr().out


# ---- 2. --all does not touch the history --------------------------------
def test_all_run_does_not_create_history(state, monkeypatch):
    assert cli(monkeypatch, state, "--all") == 0
    assert not scraper.STATE_FILE.exists()


def test_all_run_then_normal_run_still_marks_matching_roles_new(state, monkeypatch, capsys):
    cli(monkeypatch, state, "--all")
    capsys.readouterr()
    cli(monkeypatch, state)
    assert "(4 new)" in capsys.readouterr().out


def test_all_run_leaves_existing_history_byte_identical(state, monkeypatch):
    cli(monkeypatch, state)
    before = scraper.STATE_FILE.read_bytes()
    cli(monkeypatch, state, "--all")
    assert scraper.STATE_FILE.read_bytes() == before


def test_run_with_filters_off_flags_from_existing_history_without_saving(state):
    run_and_save(COMPANIES, CFG, session=FakeSession(), quiet=True)
    before = scraper.STATE_FILE.read_bytes()
    jobs, stats = scraper.run(COMPANIES, CFG, apply_filters=False, session=FakeSession(), quiet=True)
    assert stats["new"] == 4 and sum(j.is_new for j in jobs) == 4   # the 4 unmatched roles
    assert scraper.STATE_FILE.read_bytes() == before


# ---- 3. --company keeps every other entry ------------------------------
def test_company_run_records_only_that_company_and_keeps_others(state, monkeypatch):
    scraper.STATE_FILE.parent.mkdir()
    other = {"someone|else|role": "2026-01-01", "zzz|gone|role": "2025-06-01"}
    scraper.STATE_FILE.write_text(json.dumps(other))
    assert cli(monkeypatch, state, "--company", "Acme Lever") == 0
    saved = json.loads(scraper.STATE_FILE.read_text())
    assert {k: saved[k] for k in other} == other
    added = set(saved) - set(other)
    assert len(added) == 1 and "platform engineer" in next(iter(added)).lower()


# ---- 4. atomic writes ---------------------------------------------------
@pytest.mark.parametrize("save,name", [("save_seen", "STATE_FILE"), ("save_cache", "DISCOVERY_CACHE")])
def test_failed_replace_keeps_old_file_and_removes_temp(state, monkeypatch, save, name):
    path = getattr(scraper, name)
    path.parent.mkdir()
    path.write_text('{"keep": "me"}')
    monkeypatch.setattr(os, "replace", lambda *a: (_ for _ in ()).throw(OSError("nope")))
    with pytest.raises(OSError):
        getattr(scraper, save)({"new": "data"})
    assert path.read_text() == '{"keep": "me"}'
    assert [p.name for p in path.parent.iterdir()] == [path.name]


@pytest.mark.parametrize("save,name", [("save_seen", "STATE_FILE"), ("save_cache", "DISCOVERY_CACHE")])
def test_save_uses_temp_file_in_same_dir_then_replace(state, monkeypatch, save, name):
    path = getattr(scraper, name)
    calls = []
    real = os.replace
    monkeypatch.setattr(os, "replace", lambda a, b: (calls.append((Path(a), Path(b))), real(a, b)))
    getattr(scraper, save)({"a": "1"})
    (src, dst), = calls
    assert dst == path and src != path and src.parent == path.parent
    assert json.loads(path.read_text()) == {"a": "1"}
    assert [p.name for p in path.parent.iterdir()] == [path.name]


# ---- 5. damaged state files ---------------------------------------------
@pytest.mark.parametrize("raw", ["{not json", "", "[1, 2]", '"text"', "null"])
@pytest.mark.parametrize("load,name", [("load_seen", "STATE_FILE"), ("load_cache", "DISCOVERY_CACHE")])
def test_damaged_state_file_warns_and_starts_fresh(state, capsys, raw, load, name):
    path = getattr(scraper, name)
    path.parent.mkdir()
    path.write_text(raw)
    assert getattr(scraper, load)() == {}
    err = capsys.readouterr().err.strip()
    assert len(err.splitlines()) == 1
    assert path.name in err and "starting fresh" in err
    assert path.read_text() == raw   # not deleted


def test_run_continues_with_damaged_files_and_replaces_them(state, capsys):
    scraper.STATE_FILE.parent.mkdir()
    scraper.STATE_FILE.write_text("{broken")
    scraper.DISCOVERY_CACHE.write_text("[]")
    jobs, stats = run_and_save(COMPANIES, CFG, session=FakeSession(), quiet=True)
    assert stats["new"] == 4
    err = capsys.readouterr().err
    assert "seen.json" in err and "cache.json" in err
    assert len(json.loads(scraper.STATE_FILE.read_text())) == 4
    assert isinstance(json.loads(scraper.DISCOVERY_CACHE.read_text()), dict)


def test_valid_state_files_give_no_warning(state, capsys):
    run_and_save(COMPANIES, CFG, session=FakeSession(), quiet=True)
    run_and_save(COMPANIES, CFG, session=FakeSession(), quiet=True)
    assert capsys.readouterr().err == ""


# ---- file modes stay as before (0o666 & ~umask; existing mode kept) -------
@pytest.mark.parametrize("save,name", [("save_seen", "STATE_FILE"), ("save_cache", "DISCOVERY_CACHE")])
@pytest.mark.parametrize("umask,expected", [(0o077, 0o600), (0o002, 0o664), (0o022, 0o644)])
def test_new_state_file_mode_follows_umask(state, save, name, umask, expected):
    path = getattr(scraper, name)
    old = os.umask(umask)
    try:
        getattr(scraper, save)({"a": "1"})
    finally:
        os.umask(old)
    assert (path.stat().st_mode & 0o777) == expected


@pytest.mark.parametrize("save,name", [("save_seen", "STATE_FILE"), ("save_cache", "DISCOVERY_CACHE")])
def test_existing_state_file_keeps_its_mode(state, save, name):
    path = getattr(scraper, name)
    path.parent.mkdir()
    path.write_text("{}")
    path.chmod(0o640)
    getattr(scraper, save)({"a": "1"})
    assert (path.stat().st_mode & 0o777) == 0o640


# ---- review R1: unreadable vs damaged ------------------------------------
class CountingSession(FakeSession):
    created = []

    def __init__(self):
        super().__init__()
        CountingSession.created.append(self)


@pytest.mark.parametrize("name", ["STATE_FILE", "DISCOVERY_CACHE"])
def test_unreadable_state_file_stops_before_scraping(state, monkeypatch, capsys, name):
    path = getattr(scraper, name)
    path.mkdir(parents=True)   # a directory cannot be read as a file
    CountingSession.created = []
    monkeypatch.setattr(scraper, "make_session", CountingSession)
    assert scraper.main(write_config(state)) == 1
    out = capsys.readouterr()
    assert len(out.err.strip().splitlines()) == 1
    assert path.name in out.err and "cannot be read" in out.err and "permissions" in out.err
    assert not any(c.calls for c in CountingSession.created)
    assert not scraper.OUT_DIR.exists() and path.is_dir()


@pytest.mark.skipif(os.getuid() == 0, reason="root ignores file permissions")
def test_mode_000_state_file_stops_before_scraping(state, monkeypatch, capsys):
    scraper.STATE_FILE.parent.mkdir()
    scraper.STATE_FILE.write_text("{}")
    scraper.STATE_FILE.chmod(0)
    try:
        assert cli(monkeypatch, state) == 1
    finally:
        scraper.STATE_FILE.chmod(0o600)
    assert "cannot be read" in capsys.readouterr().err
    assert not scraper.OUT_DIR.exists()


def test_load_state_file_raises_for_unreadable(state):
    scraper.STATE_FILE.mkdir(parents=True)
    with pytest.raises(scraper.StateFileUnreadable):
        scraper.load_seen()


def test_damaged_file_is_copied_aside_and_warning_says_so(state, capsys):
    scraper.STATE_FILE.parent.mkdir()
    scraper.STATE_FILE.write_text("{broken")
    (scraper.STATE_FILE.parent / "seen.json.damaged").write_text("older")
    assert scraper.load_seen() == {}
    err = capsys.readouterr().err
    assert len(err.strip().splitlines()) == 1 and "seen.json.damaged" in err
    assert (scraper.STATE_FILE.parent / "seen.json.damaged").read_text() == "{broken"
    assert scraper.STATE_FILE.read_text() == "{broken"
    scraper.save_seen({"a": "1"})
    assert (scraper.STATE_FILE.parent / "seen.json.damaged").read_text() == "{broken"


def test_failed_copy_aside_still_continues_and_says_so(state, capsys, monkeypatch):
    scraper.STATE_FILE.parent.mkdir()
    scraper.STATE_FILE.write_text("[1]")
    monkeypatch.setattr(scraper.shutil, "copyfile", lambda *a: (_ for _ in ()).throw(OSError("no")))
    assert scraper.load_seen() == {}
    err = capsys.readouterr().err
    assert len(err.strip().splitlines()) == 1 and "could not" in err and "damaged" in err


# ---- review R2: run() never saves ----------------------------------------
def test_run_alone_never_writes_the_history(state):
    jobs, stats = scraper.run(COMPANIES, CFG, session=FakeSession(), quiet=True)
    assert not scraper.STATE_FILE.exists()
    assert stats["seen"] is not None and len(stats["seen"]) == 4


# ---- review R3: symlinked state file --------------------------------------
@pytest.mark.parametrize("save,name", [("save_seen", "STATE_FILE"), ("save_cache", "DISCOVERY_CACHE")])
def test_symlinked_state_file_is_written_through(state, save, name):
    path = getattr(scraper, name)
    path.parent.mkdir()
    real_dir = state / "elsewhere"
    real_dir.mkdir()
    target = real_dir / "real.json"
    target.write_text("{}")
    path.symlink_to(target)
    getattr(scraper, save)({"a": "1"})
    assert path.is_symlink() and path.resolve() == target.resolve()
    assert json.loads(target.read_text()) == {"a": "1"}
    assert [p.name for p in real_dir.iterdir()] == ["real.json"]
