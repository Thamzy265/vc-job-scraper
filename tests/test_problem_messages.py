"""M1-9: the end-of-run list, the --all line and the settings-file wording."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import scraper  # noqa: E402


def _main(tmp_path, monkeypatch, problems, argv_extra=(), stats_extra=None):
    cfg = tmp_path / "config.yaml"
    cfg.write_text("positions: [engineer]\n")
    comps = tmp_path / "companies.yaml"
    comps.write_text("companies:\n  - name: Ghost\n")
    monkeypatch.setattr(scraper, "OUT_DIR", tmp_path / "out")
    monkeypatch.setattr(scraper, "STATE_FILE", tmp_path / "state" / "seen.json")
    stats = {"date": "2026-12-07", "total": 0, "matched": 0, "new": 0, "companies_ok": 0,
             "problems": problems, **(stats_extra or {})}
    monkeypatch.setattr(scraper, "run", lambda *a, **k: ([], stats))
    return scraper.main(["--config", str(cfg), "--companies", str(comps), *argv_extra])


PROBLEMS = [
    ("Ghost", "no public board found — pin ats/slug in your companies file"),
    ("Hollow", "no board with open roles found — empty board at greenhouse:hollow; "
               "pin ats/slug in your companies file if that is right"),
    ("Pinned", "pinned board not found"),
    ("Odd", "unexpected reply (KeyError)"),
    ("Flaky", scraper.TEMP_NOTE + " (nothing saved)"),
]


# ---- 2 and 3: each problem company gets its own reason ----------------------------
def test_each_problem_has_its_own_heading(tmp_path, monkeypatch, capsys):
    _main(tmp_path, monkeypatch, PROBLEMS)
    out = capsys.readouterr().out
    for name, heading in [("Ghost", "no public board found"), ("Hollow", "only an empty board"),
                          ("Pinned", "pinned board that was not found"), ("Odd", "a reply the tool could not read"),
                          ("Flaky", "temporary error")]:
        assert "1 company " in out and heading in out, heading
        # the name sits in the block that follows its own heading, not another one
        block = out.split(heading)[1].split("\n\n")[0]
        assert name in block
    for other, heading in [("Ghost", "only an empty board"), ("Hollow", "no public board found")]:
        assert other not in out.split(heading)[1].split("\n\n")[0]


def test_empty_board_company_is_listed_with_its_board(tmp_path, monkeypatch, capsys):
    _main(tmp_path, monkeypatch, PROBLEMS)
    assert "Hollow (greenhouse:hollow)" in capsys.readouterr().out


def test_temporary_heading_does_not_claim_saved_boards_were_kept(tmp_path, monkeypatch, capsys):
    _main(tmp_path, monkeypatch, [("Flaky", scraper.TEMP_NOTE + " (nothing saved)")])
    out = capsys.readouterr().out
    assert "temporary error" in out and "saved boards kept" not in out


# ---- 9: name the user's own file --------------------------------------------------
def test_notes_do_not_name_the_shipped_companies_file():
    class S:
        def get(self, *a, **k):
            raise AssertionError

    def fake(slug, name, backers, session):
        return None
    saved = dict(scraper.FETCHERS)
    try:
        for k in scraper.FETCHERS:
            scraper.FETCHERS[k] = fake
        _, _, note = scraper.scrape_company({"name": "Acme"}, {}, S())
    finally:
        scraper.FETCHERS.update(saved)
    assert "your companies file" in note and "companies.yaml" not in note


def test_empty_board_note_does_not_name_the_shipped_companies_file():
    class R:
        status_code = 200

        def json(self):
            return {"jobs": []}

    class S:
        def get(self, *a, **k):
            return R()
    _, _, note = scraper.scrape_company({"name": "Acme", "ats": "greenhouse"}, {}, S())
    assert "empty board at" in note and "your companies file" in note and "companies.yaml" not in note


def test_no_positions_message_with_config_names_that_file(tmp_path, capsys):
    cfg = tmp_path / "mine.yaml"
    cfg.write_text("positions: []\n")
    assert scraper.main(["--config", str(cfg)]) == 1
    out = capsys.readouterr().out
    assert "mine.yaml" in out and "config.local.yaml" not in out


def test_no_positions_message_without_config_is_generic(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(scraper, "CONFIG_FILE", tmp_path / "config.yaml")
    (tmp_path / "config.yaml").write_text("positions: []\n")
    assert scraper.main([]) == 1
    out = capsys.readouterr().out
    assert "your settings file" in out and "config.local.yaml" not in out


# ---- 5: --all does not print "N new" ----------------------------------------------
def test_all_run_does_not_say_new(tmp_path, monkeypatch, capsys):
    _main(tmp_path, monkeypatch, [], ["--all"], {"matched": 5, "new": 3, "companies_ok": 1, "seen": None})
    out = capsys.readouterr().out
    assert "3 new" not in out and "not recorded as seen" in out


def test_normal_run_still_says_new(tmp_path, monkeypatch, capsys):
    _main(tmp_path, monkeypatch, [], [], {"matched": 5, "new": 3, "companies_ok": 1, "seen": {}})
    assert "3 new" in capsys.readouterr().out




# ---- review R2: the --all report says it is unfiltered --------------------------------
def _report(tmp_path, apply_filters):
    from test_scraper import CFG, COMPANIES, FakeSession
    jobs, stats = scraper.run(COMPANIES, CFG, apply_filters=apply_filters,
                              session=FakeSession(), quiet=True)
    scraper.write_html(jobs, tmp_path / "r.html", stats)
    return (tmp_path / "r.html").read_text(encoding="utf-8"), jobs, stats


def test_all_report_says_filters_off_and_not_matching_roles(tmp_path, monkeypatch):
    monkeypatch.setattr(scraper, "STATE_FILE", tmp_path / "seen.json")
    monkeypatch.setattr(scraper, "DISCOVERY_CACHE", tmp_path / "cache.json")
    page, jobs, stats = _report(tmp_path, apply_filters=False)
    assert "filters off (not recorded as seen)" in page
    assert "matching roles (" not in page
    assert f"{stats['matched']} roles, filters off" in page
    assert f"from {stats['companies_ok']} companies · {stats['total']} roles scanned" in page
    assert "badge>NEW<" in page   # the NEW badges stay


def test_normal_report_still_says_matching_roles(tmp_path, monkeypatch):
    monkeypatch.setattr(scraper, "STATE_FILE", tmp_path / "seen.json")
    monkeypatch.setattr(scraper, "DISCOVERY_CACHE", tmp_path / "cache.json")
    page, jobs, stats = _report(tmp_path, apply_filters=True)
    assert "matching roles (" in page and "filters off" not in page


# ---- review R10: the per-company note names the file the user passed -------------------
def test_cross_note_names_the_companies_file_in_use(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(scraper, "STATE_FILE", tmp_path / "seen.json")
    monkeypatch.setattr(scraper, "DISCOVERY_CACHE", tmp_path / "cache.json")

    class S:
        def get(self, *a, **k):
            raise AssertionError("no network")

    monkeypatch.setattr(scraper, "FETCHERS", {k: (lambda *a: None) for k in scraper.FETCHERS})
    scraper.run([{"name": "Ghost"}], {}, session=S(), companies_file="team.yaml")
    out = capsys.readouterr().out
    assert "✗ Ghost" in out and "team.yaml" in out and "your companies file" not in out


def test_cross_note_through_main_names_team_yaml(tmp_path, monkeypatch, capsys):
    cfg = tmp_path / "config.yaml"
    cfg.write_text("positions: [engineer]\n")
    comps = tmp_path / "team.yaml"
    comps.write_text("companies:\n  - name: Ghost\n")
    monkeypatch.setattr(scraper, "OUT_DIR", tmp_path / "out")
    monkeypatch.setattr(scraper, "STATE_FILE", tmp_path / "state" / "seen.json")
    monkeypatch.setattr(scraper, "DISCOVERY_CACHE", tmp_path / "state" / "ats_cache.json")
    monkeypatch.setattr(scraper, "FETCHERS", {k: (lambda *a: None) for k in scraper.FETCHERS})
    scraper.main(["--config", str(cfg), "--companies", str(comps)])
    cross = [l for l in capsys.readouterr().out.splitlines() if "✗ Ghost" in l][0]
    assert "team.yaml" in cross


def test_cross_note_without_a_named_file_stays_generic(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(scraper, "STATE_FILE", tmp_path / "seen.json")
    monkeypatch.setattr(scraper, "DISCOVERY_CACHE", tmp_path / "cache.json")
    monkeypatch.setattr(scraper, "FETCHERS", {k: (lambda *a: None) for k in scraper.FETCHERS})
    scraper.run([{"name": "Ghost"}], {}, session=object())
    out = capsys.readouterr().out
    assert "your companies file" in out and "companies.yaml" not in out


# ---- review R5: the output and state folders must be writable before scraping ----------
import os  # noqa: E402

import pytest  # noqa: E402

not_root = pytest.mark.skipif(os.geteuid() == 0, reason="root can write anywhere")


def _writable_world(tmp_path, monkeypatch):
    monkeypatch.setattr(scraper, "OUT_DIR", tmp_path / "output")
    monkeypatch.setattr(scraper, "STATE_FILE", tmp_path / "state" / "seen.json")
    monkeypatch.setattr(scraper, "DISCOVERY_CACHE", tmp_path / "state" / "ats_cache.json")
    cfg = tmp_path / "config.yaml"
    cfg.write_text("positions: [engineer]\n")
    comps = tmp_path / "companies.yaml"
    comps.write_text("companies:\n  - name: Ghost\n")
    called = []
    monkeypatch.setattr(scraper, "run", lambda *a, **k: called.append(1) or ([], {}))
    return ["--config", str(cfg), "--companies", str(comps)], called


@not_root
@pytest.mark.parametrize("folder", ["output", "state"])
def test_unwritable_folder_stops_before_scraping_with_one_line(tmp_path, monkeypatch, capsys, folder):
    argv, called = _writable_world(tmp_path, monkeypatch)
    for d in ("output", "state"):
        (tmp_path / d).mkdir()
    (tmp_path / folder).chmod(0o555)
    try:
        assert scraper.main(argv) == 1
    finally:
        (tmp_path / folder).chmod(0o755)
    cap = capsys.readouterr()
    assert not called and "Traceback" not in cap.err
    lines = [l for l in cap.err.splitlines() if l.strip()]
    assert len(lines) == 1 and folder in lines[0]
    assert f"sudo chown -R {os.getuid()}:{os.getgid()} output state" in lines[0]
    assert "--user" not in lines[0]


@not_root
@pytest.mark.parametrize("name", ["report.html", "jobs.csv"])
def test_unwritable_existing_output_file_stops_before_scraping_with_one_line(
        tmp_path, monkeypatch, capsys, name):
    argv, called = _writable_world(tmp_path, monkeypatch)
    (tmp_path / "output").mkdir()
    (tmp_path / "state").mkdir()
    f = tmp_path / "output" / name
    f.write_text("old")
    f.chmod(0o444)
    try:
        assert scraper.main(argv) == 1
    finally:
        f.chmod(0o644)
    cap = capsys.readouterr()
    assert not called and "Traceback" not in cap.err and "Scanning" not in cap.out
    lines = [l for l in cap.err.splitlines() if l.strip()]
    assert len(lines) == 1 and name in lines[0]
    assert f"sudo chown -R {os.getuid()}:{os.getgid()} output state" in lines[0]
    assert f.read_text() == "old"


def test_fix_wording_has_no_ids_when_the_platform_has_none(tmp_path, monkeypatch):
    monkeypatch.delattr(os, "getuid", raising=False)
    monkeypatch.delattr(os, "getgid", raising=False)
    d = tmp_path / "output"
    d.mkdir()
    d.chmod(0o555)
    try:
        if os.access(d, os.W_OK):
            pytest.skip("folder stays writable here")
        with pytest.raises(OSError) as e:
            scraper.check_writable_folder(d)
    finally:
        d.chmod(0o755)
    msg = str(e.value)
    assert "chown" in msg and "None" not in msg and "<uid>" not in msg and "--user" not in msg


@not_root
def test_missing_folder_in_unwritable_parent_is_reported(tmp_path, monkeypatch, capsys):
    argv, called = _writable_world(tmp_path, monkeypatch)
    tmp_path.chmod(0o555)
    try:
        assert scraper.main(argv) == 1
    finally:
        tmp_path.chmod(0o755)
    err = capsys.readouterr().err
    assert not called and "output" in err and "Traceback" not in err


def test_missing_folders_are_created_at_the_start(tmp_path, monkeypatch, capsys):
    argv, called = _writable_world(tmp_path, monkeypatch)
    # run is stubbed, so main stops after it; only the folder check is of interest here
    try:
        scraper.main(argv)
    except Exception:
        pass
    assert called and (tmp_path / "output").is_dir() and (tmp_path / "state").is_dir()
