"""M1-9 tester, round 2: independent tests for the reviewer fixes R1-R13.

Offline. Fake job boards come from tests/test_scraper.py (FakeSession). Each test is written
from the review finding, not from the developer's tests. Permission tests are skipped as root.
"""
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import scraper  # noqa: E402
from test_scraper import CFG, FakeSession  # noqa: E402

not_root = pytest.mark.skipif(os.geteuid() == 0, reason="root can write and enter any folder")

CFG_TEXT = "positions: [engineer, developer]\nmin_score: 0\n"
FIX = "chown"


class NoNetwork:
    """A session that fails the test on any request, and counts attempts."""
    def __init__(self):
        self.calls = []

    def get(self, url, **kw):
        self.calls.append(url)
        raise AssertionError(f"network call before the folder check: {url}")


class CountingSession(FakeSession):
    pass


@pytest.fixture
def world(tmp_path, monkeypatch):
    out, state = tmp_path / "output", tmp_path / "state"
    monkeypatch.setattr(scraper, "OUT_DIR", out)
    monkeypatch.setattr(scraper, "STATE_FILE", state / "seen.json")
    monkeypatch.setattr(scraper, "DISCOVERY_CACHE", state / "ats_cache.json")
    monkeypatch.setattr(scraper.time, "sleep", lambda s: None)
    cfg = tmp_path / "config.yaml"
    cfg.write_text(yaml.safe_dump(CFG))
    comps = tmp_path / "companies.yaml"
    comps.write_text(yaml.safe_dump({"companies": [
        {"name": "AcmeGH"}, {"name": "Acme WK", "ats": "workable", "slug": "acmewk"},
        {"name": "Ghost Co"}]}))
    monkeypatch.setattr(scraper, "CONFIG_FILE", cfg)
    monkeypatch.setattr(scraper, "COMPANIES_FILE", comps)
    sess = CountingSession()
    monkeypatch.setattr(scraper, "make_session", lambda: sess)
    return type("W", (), {"tmp": tmp_path, "out": out, "state": state, "cfg": cfg,
                          "comps": comps, "sess": sess})


def main(w, *extra):
    return scraper.main(["--config", str(w.cfg), "--companies", str(w.comps), *extra])


def lone_line(capsys):
    cap = capsys.readouterr()
    text = cap.out + cap.err
    assert "Traceback" not in text
    return cap, [ln for ln in cap.err.splitlines() if ln.strip()]


def nothing_written(w):
    assert not (w.out / "report.html").exists() and not (w.out / "jobs.csv").exists()
    assert not (w.state / "seen.json").exists() and not (w.state / "ats_cache.json").exists()


# ======================================================================================
# R5: check_writable_folder, before any network call
# ======================================================================================
def assert_stopped(w, capsys, folder_name):
    assert w.sess.calls == []                         # no network at all
    cap, err = lone_line(capsys)
    assert len(err) == 1 and f"the {folder_name} folder" in err[0]
    assert FIX in err[0] and "--user" not in err[0]   # says the chown fix
    assert "Scanning" not in cap.out                  # never got as far as scraping
    nothing_written(w)


@not_root
def test_existing_but_unwritable_output_folder_stops_before_any_request(world, capsys):
    world.out.mkdir()
    world.out.chmod(stat.S_IRUSR | stat.S_IXUSR)
    try:
        assert main(world) == 1
    finally:
        world.out.chmod(0o700)
    assert_stopped(world, capsys, "output")


@not_root
def test_existing_but_unwritable_state_folder_stops_before_any_request(world, capsys):
    world.state.mkdir()
    world.state.chmod(stat.S_IRUSR | stat.S_IXUSR)
    try:
        assert main(world) == 1
    finally:
        world.state.chmod(0o700)
    assert_stopped(world, capsys, "state")


@not_root
def test_folder_without_search_permission_counts_as_unwritable(world, capsys):
    """Write but no execute: files cannot be created inside it, so it is not writable."""
    world.out.mkdir()
    world.out.chmod(stat.S_IWUSR)
    try:
        assert main(world) == 1
    finally:
        world.out.chmod(0o700)
    assert_stopped(world, capsys, "output")


@not_root
def test_missing_state_folder_in_an_unwritable_parent_stops_cleanly(world, capsys, monkeypatch):
    parent = world.tmp / "ro-parent"
    parent.mkdir()
    monkeypatch.setattr(scraper, "STATE_FILE", parent / "state" / "seen.json")
    monkeypatch.setattr(scraper, "DISCOVERY_CACHE", parent / "state" / "ats_cache.json")
    parent.chmod(stat.S_IRUSR | stat.S_IXUSR)
    try:
        assert main(world) == 1
    finally:
        parent.chmod(0o700)
    assert world.sess.calls == []
    cap, err = lone_line(capsys)
    assert len(err) == 1 and "the state folder" in err[0] and FIX in err[0]
    assert not (parent / "state").exists()
    assert not (world.out / "report.html").exists()


def test_missing_folders_are_created_and_the_run_goes_on(world, capsys):
    assert not world.out.exists() and not world.state.exists()
    assert main(world) == 0
    assert world.out.is_dir() and world.state.is_dir()
    assert (world.out / "report.html").exists() and (world.state / "seen.json").exists()
    assert world.sess.calls                            # the network was used after the check


def test_folders_are_created_before_the_first_request(world, monkeypatch):
    seen_at_first_call = {}

    class Probe(FakeSession):
        def get(self, url, **kw):
            seen_at_first_call.setdefault("out", world.out.is_dir())
            seen_at_first_call.setdefault("state", world.state.is_dir())
            return super().get(url, **kw)
    monkeypatch.setattr(scraper, "make_session", Probe)
    assert main(world) == 0
    assert seen_at_first_call == {"out": True, "state": True}


@pytest.mark.parametrize("which", ["output", "state"])
def test_a_file_where_the_folder_should_be_is_one_line_exit_1(world, capsys, which):
    blocker = world.out if which == "output" else world.state
    blocker.write_text("i am a file")
    assert main(world) == 1
    assert world.sess.calls == []
    cap, err = lone_line(capsys)
    assert len(err) == 1
    if which == "output":
        assert "the output folder" in err[0] and FIX in err[0]
    else:   # the state-file readability check fires first: still one line, names the path
        assert "state" in err[0] and "cannot be read" in err[0]
    assert blocker.read_text() == "i am a file"        # left as it was


@not_root
def test_unwritable_output_leaves_an_existing_seen_file_untouched(world, capsys):
    world.state.mkdir()
    (world.state / "seen.json").write_text('{"old|k": "2026-01-01"}\n')
    before = (world.state / "seen.json").read_bytes()
    world.out.mkdir()
    world.out.chmod(stat.S_IRUSR | stat.S_IXUSR)
    try:
        assert main(world) == 1
    finally:
        world.out.chmod(0o700)
    assert (world.state / "seen.json").read_bytes() == before
    assert world.sess.calls == []


@not_root
def test_all_flag_also_runs_the_folder_check(world, capsys):
    world.out.mkdir()
    world.out.chmod(stat.S_IRUSR | stat.S_IXUSR)
    try:
        assert main(world, "--all") == 1
    finally:
        world.out.chmod(0o700)
    assert_stopped(world, capsys, "output")


@not_root
def test_check_writable_folder_message_has_the_path_and_no_newline(tmp_path):
    d = tmp_path / "output"
    d.mkdir()
    d.chmod(stat.S_IRUSR | stat.S_IXUSR)
    try:
        with pytest.raises(OSError) as e:
            scraper.check_writable_folder(d)
    finally:
        d.chmod(0o700)
    msg = str(e.value)
    assert str(d) in msg and "\n" not in msg
    assert f"chown -R {os.getuid()}:{os.getgid()}" in msg and "--user" not in msg


def test_check_writable_folder_is_quiet_for_a_good_folder_and_idempotent(tmp_path):
    d = tmp_path / "a" / "b"
    scraper.check_writable_folder(d)
    scraper.check_writable_folder(d)
    assert d.is_dir() and list(d.iterdir()) == []      # leaves nothing behind (no probe file)


def test_no_request_is_made_when_the_folder_check_fails_even_with_a_failing_session(
        world, capsys, monkeypatch):
    """Strict form of 'before any network call': a session that blows up on use."""
    ns = NoNetwork()
    monkeypatch.setattr(scraper, "make_session", lambda: ns)
    world.out.write_text("file")
    assert main(world) == 1
    assert ns.calls == []


# ======================================================================================
# R8: a settings path inside a folder the user cannot enter
# ======================================================================================
def one_line_exit_1(capsys, code):
    cap = capsys.readouterr()
    text = cap.out + cap.err
    assert code == 1 and "Traceback" not in text
    errs = [ln for ln in cap.err.splitlines() if ln.strip()]
    assert len(errs) == 1, errs
    return errs[0]


@not_root
@pytest.mark.parametrize("flag", ["--config", "--companies"])
def test_named_file_in_a_locked_folder_is_one_line(tmp_path, capsys, flag):
    locked = tmp_path / "locked"
    locked.mkdir()
    (locked / "team.yaml").write_text("positions: [a]\ncompanies: []\n")
    locked.chmod(0)
    try:
        code = scraper.main([flag, str(locked / "team.yaml")])
    finally:
        locked.chmod(0o755)
    assert "team.yaml" in one_line_exit_1(capsys, code)


@not_root
@pytest.mark.parametrize("which", ["config", "companies"])
def test_default_files_and_their_local_files_in_a_locked_folder_are_one_line(
        tmp_path, monkeypatch, capsys, which):
    """config.yaml / config.local.yaml (and the companies pair) sit in a folder with mode 000."""
    good = tmp_path / "good"
    good.mkdir()
    locked = tmp_path / "locked"
    locked.mkdir()
    (good / "config.yaml").write_text(CFG_TEXT)
    (good / "companies.yaml").write_text("companies:\n  - name: X\n")
    for name in ("config.yaml", "config.local.yaml", "companies.yaml", "companies.local.yaml"):
        (locked / name).write_text("{}\n")
    cfg_dir, comp_dir = (locked, good) if which == "config" else (good, locked)
    monkeypatch.setattr(scraper, "CONFIG_FILE", cfg_dir / "config.yaml")
    monkeypatch.setattr(scraper, "COMPANIES_FILE", comp_dir / "companies.yaml")
    monkeypatch.setattr(scraper, "make_session", NoNetwork)
    locked.chmod(0)
    try:
        code = scraper.main([])
    finally:
        locked.chmod(0o755)
    assert f"{which}" in one_line_exit_1(capsys, code)


@not_root
@pytest.mark.parametrize("name", ["config.local.yaml", "companies.local.yaml"])
def test_local_file_that_is_a_folder_with_no_permissions_is_one_line(
        tmp_path, monkeypatch, capsys, name):
    (tmp_path / "config.yaml").write_text(CFG_TEXT)
    (tmp_path / "companies.yaml").write_text("companies:\n  - name: X\n")
    monkeypatch.setattr(scraper, "CONFIG_FILE", tmp_path / "config.yaml")
    monkeypatch.setattr(scraper, "COMPANIES_FILE", tmp_path / "companies.yaml")
    d = tmp_path / name
    d.mkdir()
    d.chmod(0)
    try:
        code = scraper.main([])
    finally:
        d.chmod(0o755)
    line = one_line_exit_1(capsys, code)
    assert line.startswith(f"{name}: this is a folder")


# ======================================================================================
# R7: Docker advice only for the two local-file names
# ======================================================================================
@pytest.mark.parametrize("name,docker", [
    ("config.local.yaml", True), ("companies.local.yaml", True),
    ("config.yaml", False), ("companies.yaml", False), ("Config.Local.yaml", False),
    ("config.local.yml", False), ("my.config.local.yaml", False), ("local.yaml", False),
    ("team", False), ("config.local.yaml.bak", False), ("café settings.yaml", False),
])
def test_folder_error_gives_mount_advice_only_for_the_two_local_file_names(tmp_path, name, docker):
    folder = tmp_path / name
    folder.mkdir()
    with pytest.raises(scraper.SettingsError) as e:
        scraper._read_mapping(folder)
    msg = str(e.value)
    assert msg.startswith(f"{name}: this is a folder, not a file")
    assert ("--mount" in msg) is docker
    assert ("name the YAML file" in msg) is (not docker)
    assert "\n" not in msg


def test_named_config_folder_called_config_local_yaml_still_gets_the_advice(tmp_path, capsys):
    d = tmp_path / "config.local.yaml"
    d.mkdir()
    code = scraper.main(["--config", str(d)])
    assert code == 1
    assert "--mount" in capsys.readouterr().err


def test_named_companies_folder_called_anything_else_gets_no_docker_advice(tmp_path, capsys):
    d = tmp_path / "list"
    d.mkdir()
    code = scraper.main(["--companies", str(d)])
    err = capsys.readouterr().err
    assert code == 1 and "--mount" not in err and "name the YAML file" in err


# ======================================================================================
# R2: --all report says filters off
# ======================================================================================
def page(w):
    return (w.out / "report.html").read_text(encoding="utf-8")


def meta(html):
    return re.search(r'<div class="meta">(.*?)</div>', html, re.S).group(1)


def test_all_report_meta_line_says_filters_off_and_never_matching_roles(world, capsys):
    assert main(world, "--all") == 0
    m = meta(page(world))
    assert "filters off (not recorded as seen)" in m
    assert "matching roles" not in m and " new)" not in m
    assert re.search(r"\d+ roles, filters off", m)
    assert "roles scanned" in m


def test_all_with_company_still_says_filters_off_and_only_that_company(world, capsys):
    assert main(world, "--all", "--company", "acmegh") == 0
    html = page(world)
    m = meta(html)
    assert "filters off" in m and "matching roles" not in m
    assert "from 1 companies" in m
    assert "Senior Full Stack Engineer" in html and "Platform Engineer" not in html


def test_all_run_does_not_record_seen_and_report_does_not_claim_new_count(world, capsys):
    main(world, "--all")
    assert not (world.state / "seen.json").exists()
    assert not re.search(r"\(\d+ new\)", meta(page(world)))


def test_normal_report_is_unchanged_matching_roles_with_new_count(world, capsys):
    assert main(world) == 0
    m = meta(page(world))
    n = re.search(r"(\d+) matching roles \((\d+) new\) from 2 companies", m)
    assert n and n.group(1) == n.group(2) and int(n.group(1)) > 0   # first run: all are new
    assert "filters off" not in m
    # second run: same roles, none new
    assert main(world) == 0
    assert re.search(r"\d+ matching roles \(0 new\)", meta(page(world)))


def test_normal_report_with_company_flag_is_unchanged_wording(world, capsys):
    assert main(world, "--company", "acme wk") == 0
    m = meta(page(world))
    assert re.search(r"\d+ matching roles \(\d+ new\) from 1 companies", m)


def test_write_html_without_the_flag_defaults_to_the_matching_roles_wording(tmp_path):
    """Callers that build stats by hand (older shape, no filters_off key) keep working."""
    stats = {"date": "2026-01-01", "total": 3, "matched": 2, "new": 1, "companies_ok": 1,
             "problems": [], "seen": {}}
    scraper.write_html([], tmp_path / "r.html", stats)
    assert "2 matching roles (1 new)" in (tmp_path / "r.html").read_text(encoding="utf-8")


# ======================================================================================
# R10: the file the user named appears in the ✗ notes; default wording otherwise
# ======================================================================================
@pytest.mark.parametrize("fname", [
    "team list.yaml", "café équipe.yaml", "日本 会社.yaml", "a'b&c<d>.yaml",
])
def test_named_companies_path_with_odd_characters_is_in_the_cross_notes(tmp_path, monkeypatch,
                                                                       capsys, fname):
    monkeypatch.setattr(scraper.time, "sleep", lambda s: None)
    monkeypatch.setattr(scraper, "OUT_DIR", tmp_path / "out")
    monkeypatch.setattr(scraper, "STATE_FILE", tmp_path / "s" / "seen.json")
    monkeypatch.setattr(scraper, "DISCOVERY_CACHE", tmp_path / "s" / "c.json")
    monkeypatch.setattr(scraper, "make_session", FakeSession)
    sub = tmp_path / "my folder"
    sub.mkdir()
    comps = sub / fname
    comps.write_text(yaml.safe_dump({"companies": [{"name": "Ghost Co"}]}))
    cfg = tmp_path / "config.yaml"
    cfg.write_text(yaml.safe_dump(CFG))
    assert scraper.main(["--config", str(cfg), "--companies", str(comps)]) == 0
    out = capsys.readouterr().out
    cross = [ln for ln in out.splitlines() if ln.startswith("  ✗ Ghost Co")]
    assert len(cross) == 1
    assert f"pin ats/slug in {comps}" in cross[0]
    assert "your companies file" not in out


def test_without_companies_flag_the_cross_notes_use_the_default_wording(world, monkeypatch, capsys):
    assert scraper.main(["--config", str(world.cfg)]) == 0
    out = capsys.readouterr().out
    cross = [ln for ln in out.splitlines() if ln.startswith("  ✗ ")]
    assert cross and all("pin ats/slug in your companies file" in ln for ln in cross)
    assert "companies.yaml" not in " ".join(cross)


def test_scrape_company_called_the_old_way_still_works_and_uses_default_wording():
    """Older callers pass three arguments; the note names 'your companies file'."""
    name, jobs, note = scraper.scrape_company({"name": "Ghost Co"}, {}, FakeSession())
    assert jobs is None and note.endswith("pin ats/slug in your companies file")


def test_scrape_company_names_the_file_given_in_both_not_found_notes():
    _, _, missing = scraper.scrape_company({"name": "Ghost Co"}, {}, FakeSession(), "x y.yaml")
    assert missing.endswith("pin ats/slug in x y.yaml")


# ======================================================================================
# R6 / R12 / R13 / R9: repository files
# ======================================================================================
def test_dependabot_docker_ignore_has_exactly_the_agreed_shape():
    cfg = yaml.safe_load((ROOT / ".github/dependabot.yml").read_text())
    docker = [u for u in cfg["updates"] if u["package-ecosystem"] == "docker"]
    assert len(docker) == 1
    assert docker[0]["ignore"] == [{"dependency-name": "python",
                                    "update-types": ["version-update:semver-major",
                                                     "version-update:semver-minor"]}]
    for u in cfg["updates"]:
        if u["package-ecosystem"] != "docker":
            assert "ignore" not in u               # the other ecosystems are not muted
    assert docker[0]["directory"] == "/"


def test_workflow_bot_name_and_email_are_a_matching_pair():
    raw = (ROOT / ".github/workflows/daily.yml").read_text()
    names = re.findall(r'git config user\.name "([^"]*)"', raw)
    emails = re.findall(r'git config user\.email "([^"]*)"', raw)
    assert names == ["github-actions[bot]"]
    assert emails == ["41898282+github-actions[bot]@users.noreply.github.com"]
    assert "job-scan-bot" not in raw
    assert not re.search(r"user\.(name|email)\s+['\"]?(?!github-actions)", raw.replace(
        'git config user.name "github-actions[bot]"', "").replace(
        'git config user.email "41898282+github-actions[bot]@users.noreply.github.com"', ""))


def test_dockerfile_from_line_has_a_tag_and_a_64_hex_digest_once():
    lines = [ln for ln in (ROOT / "Dockerfile").read_text().splitlines() if ln.startswith("FROM ")]
    assert len(lines) == 1                                   # a single stage
    assert re.fullmatch(r"FROM python:3\.12\.\d+-slim@sha256:[0-9a-f]{64}", lines[0])


LOCK_FILES_SKIPPED = ("docs/qa/", "docs/status.md", "docs/PLAN.md", "tests/")


def test_every_live_mention_of_the_lock_script_command_says_python3_12():
    files = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True,
                           check=True).stdout.split()
    found = 0
    for f in files:
        if f.startswith(LOCK_FILES_SKIPPED) or not (ROOT / f).is_file():
            continue
        try:
            text = (ROOT / f).read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for ln in text.splitlines():
            if "scripts/lock.py" not in ln:
                continue
            for m in re.finditer(r"(python[\w.]*)\s+(?:\./)?scripts/lock\.py", ln):
                found += 1
                assert m.group(1) == "python3.12", (f, ln)
    assert found >= 5          # README x2, dependabot, lock.py docstring, lock.py header text


def test_lock_file_header_matches_the_script_header_line_for_line():
    script = (ROOT / "scripts/lock.py").read_text()
    lock = (ROOT / "requirements-lock.txt").read_text().splitlines()[:3]
    for ln in lock:
        assert ln.startswith("#")
        assert ln.removeprefix("# ").replace('"', '\\"') in script, ln
    assert "python3.12 scripts/lock.py" in lock[2]


# ======================================================================================
# R1 / R3 / R4 / R11: README
# ======================================================================================
README = (ROOT / "README.md").read_text()


def option2():
    return README.split("### Option 2: GitHub Actions")[1].split("## Updating the pinned packages")[0]


def steps(text):
    """{number: text} for the numbered steps at the start of a line."""
    parts = re.split(r"^(\d+)\. ", text, flags=re.M)
    return {int(parts[i]): parts[i + 1].split("\n\n")[0] for i in range(1, len(parts) - 1, 2)}


def test_fork_enable_step_comes_before_the_step_that_sets_daily_scan():
    s = steps(option2())
    enable = [n for n, t in s.items() if "Enable workflow" in t and "Daily job scan" in t]
    setvar = [n for n, t in s.items() if "New\n   repository variable" in t or "`DAILY_SCAN`" in t
              and "name it" in t]
    assert len(enable) == 1 and len(setvar) == 1, (enable, setvar)
    assert enable[0] < setvar[0]
    assert "disabled" in s[enable[0]]


def test_enable_step_comes_before_the_how_to_tell_it_is_on_paragraph():
    opt = option2()
    assert opt.index("Enable workflow") < opt.index("To tell that the daily run is on")
    # and the first mention of DAILY_SCAN in the numbered steps is after the enable step
    first_numbered = opt.index("\n1. ")
    assert opt.index("Enable workflow", first_numbered) < opt.index("`DAILY_SCAN`", first_numbered)


def test_readme_has_no_stale_code_security_menu_name():
    assert "Code security" not in README
    assert "Advanced Security" in README


def test_dependabot_fork_step_names_a_menu_and_the_switch():
    tail = README.split("In a fork, Dependabot is off")[1].split("\n\n")[0]
    assert "Settings" in tail and "Dependabot version updates" in tail


def test_bypass_list_advice_is_conditional_and_comes_after_the_dependable_fixes():
    opt = option2()
    para = opt.split("The run pushes its results to the branch it runs on.")[1].split("\n\n")[0]
    para = " ".join(para.split())
    bypass = para.index("bypass list")
    lead = para.index("run the daily scan on a branch without such a rule")
    assert lead < bypass
    before = para[:bypass]
    assert "If your ruleset offers it" in before[before.rfind("."):]   # conditional, same sentence
    assert "ask for the rule to let the Actions bot push" not in para    # the old unconditional advice
    for rule in ("Restrict updates", "Lock branch", "Restrict who can push"):
        assert rule in para


def test_readme_recommends_a_separate_clone_for_local_runs_on_a_workflow_fork():
    flat = " ".join(README.split())
    assert "run the tool locally in a separate clone" in flat
    assert "output/" in flat.split("separate clone")[1][:200]
