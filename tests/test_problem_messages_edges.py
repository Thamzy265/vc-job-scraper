"""M1-9 tester: end-of-run problem blocks, --all, and which settings file the messages name.

Offline. Fake job-board replies come from tests/test_board_outage.py (Session, Resp)."""
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import scraper  # noqa: E402
from test_board_outage import GH, GH_PAYLOAD, Resp, Session  # noqa: E402

WK = "apply.workable.com/api/v1/widget/accounts/"
MISSING = "no public board found — pin ats/slug in your companies file"
EMPTY = ("no board with open roles found — empty board at {b}; "
         "pin ats/slug in your companies file if that is right")
PINNED = "pinned board not found"
ODD = "unexpected reply (KeyError)"


def block_after(out: str, heading: str) -> str:
    """The text of the block that follows a heading, up to the next blank line."""
    return out.split(heading, 1)[1].split("\n\n")[0]


def problems_out(capsys, problems, companies_file="your companies file"):
    scraper.print_problems(problems, companies_file)
    return capsys.readouterr().out


# ---- a mix of every reason in one run --------------------------------------------
MIX = [
    ("Ghost", MISSING), ("Phantom", MISSING),
    ("Hollow", EMPTY.format(b="greenhouse:hollow")),
    ("Void", EMPTY.format(b="workable:void")),
    ("Pinned", PINNED), ("Odd", ODD),
    ("Flaky", scraper.TEMP_NOTE + " (nothing saved)"),
    ("Flaky2", scraper.TEMP_NOTE + " (saved board kept)"),
    ("Flaky3", scraper.TEMP_NOTE + " (pinned board kept)"),
]


def test_every_reason_in_one_run_each_name_only_in_its_own_block(capsys):
    out = problems_out(capsys, MIX)
    blocks = {
        "had no public board found": ["Ghost", "Phantom"],
        "had only an empty board": ["Hollow (greenhouse:hollow)", "Void (workable:void)"],
        "had a pinned board that was not found": ["Pinned"],
        "gave a reply the tool could not read": ["Odd"],
        "had a temporary error": ["Flaky", "Flaky2", "Flaky3"],
    }
    everyone = {n for n, _ in MIX}
    for heading, names in blocks.items():
        block = block_after(out, heading)
        for n in names:
            assert n in block, (heading, n)
        bare = {n.split(" (")[0] for n in names}
        for other in everyone - bare:
            assert not re.search(rf"(^|[ ,]){re.escape(other)}([ ,(]|$)", block.split(":\n", 1)[-1]), (heading, other)
    assert len(re.findall(r"^\d+ compan(?:y|ies) ", out, re.M)) == 5   # one block per reason


def test_counts_and_plurals_follow_the_number_of_names(capsys):
    out = problems_out(capsys, MIX)
    assert "2 companies had no public board found" in out
    assert "2 companies had only an empty board" in out
    assert "1 company had a pinned board" in out
    assert "1 company gave a reply" in out
    assert "3 companies had a temporary error" in out


def test_every_company_is_listed_exactly_once_when_names_are_distinct(capsys):
    out = problems_out(capsys, MIX)
    for name, _ in MIX:
        assert len(re.findall(rf"(?<![\w]){re.escape(name)}(?![\w])", out)) == 1, name


def test_a_company_in_two_categories_is_listed_under_both(capsys):
    # the same name twice in companies.yaml, each with a different reason
    out = problems_out(capsys, [("Twin", MISSING), ("Twin", PINNED)])
    assert "Twin" in block_after(out, "no public board found")
    assert "Twin" in block_after(out, "pinned board that was not found")


def test_a_company_in_the_same_category_twice_is_counted_twice(capsys):
    out = problems_out(capsys, [("Twin", MISSING), ("Twin", MISSING)])
    assert "2 companies had no public board found" in out


@pytest.mark.parametrize("name", [
    "Acme, Inc.", "Zürich & Söhne", "<script>alert(1)</script>", "{braces} %s %d {0}",
    "名前株式会社", "O'Reilly \"Media\"", "back\\slash", "Foo (greenhouse:bar)", "Emoji 🚀",
])
def test_special_character_names_are_printed_verbatim(capsys, name):
    out = problems_out(capsys, [(name, MISSING), ("B", EMPTY.format(b="lever:b"))])
    assert name in block_after(out, "no public board found")
    assert "B (lever:b)" in out


def test_empty_board_with_unparseable_note_still_lists_the_company(capsys):
    out = problems_out(capsys, [("Hollow", scraper.EMPTY_NOTE)])
    assert "Hollow" in block_after(out, "only an empty board")


def test_unknown_note_falls_into_a_block_instead_of_vanishing(capsys):
    out = problems_out(capsys, [("Strange", "something nobody wrote a heading for")])
    assert "Strange" in out


def test_zero_problems_prints_no_headings_and_nothing_at_all(capsys):
    assert problems_out(capsys, []) == ""


def test_zero_problems_main_has_no_problem_wording(tmp_path, monkeypatch, capsys):
    main_with_problems(tmp_path, monkeypatch, [])
    out = capsys.readouterr().out
    for word in ("had no public", "empty board", "pinned board", "temporary", "reply the tool"):
        assert word not in out


@pytest.mark.parametrize("note", [scraper.TEMP_NOTE + " (nothing saved)",
                                  scraper.TEMP_NOTE + " (saved board kept)",
                                  scraper.TEMP_NOTE + " (pinned board kept)",
                                  scraper.TEMP_NOTE])
def test_temporary_heading_never_claims_boards_were_kept(capsys, note):
    out = problems_out(capsys, [("Flaky", note)])
    heading = out.strip().splitlines()[0]
    assert "temporary error" in heading
    assert "kept" not in heading.lower() and "saved boards" not in heading.lower()


def main_with_problems(tmp_path, monkeypatch, problems, argv_extra=(), companies_name="companies.yaml"):
    cfg = tmp_path / "config.yaml"
    cfg.write_text("positions: [engineer]\n")
    comps = tmp_path / companies_name
    comps.write_text("companies:\n  - name: Ghost\n")
    monkeypatch.setattr(scraper, "OUT_DIR", tmp_path / "out")
    monkeypatch.setattr(scraper, "STATE_FILE", tmp_path / "state" / "seen.json")
    monkeypatch.setattr(scraper, "DISCOVERY_CACHE", tmp_path / "state" / "ats_cache.json")
    stats = {"date": "2026-12-07", "total": 0, "matched": 0, "new": 0, "companies_ok": 0,
             "problems": problems, "seen": {}}
    monkeypatch.setattr(scraper, "run", lambda *a, **k: ([], stats))
    return scraper.main(["--config", str(cfg), "--companies", str(comps), *argv_extra])


def test_companies_path_with_spaces_is_named_whole_in_every_file_hint(tmp_path, monkeypatch, capsys):
    name = "my companies list (2).yaml"
    main_with_problems(tmp_path, monkeypatch, MIX, companies_name=name)
    out = capsys.readouterr().out
    full = str(tmp_path / name)
    for heading in ("had no public board found (pin their ats/slug in ",
                    "had only an empty board with no open roles (pin ats/slug in ",
                    "had a pinned board that was not found (check its ats and slug in "):
        assert heading + full in out, heading
    assert "your companies file" not in out
    assert "companies.yaml" not in out


def test_without_companies_flag_the_hint_says_your_companies_file(monkeypatch, tmp_path, capsys):
    cfg = tmp_path / "config.yaml"
    cfg.write_text("positions: [engineer]\n")
    shipped = tmp_path / "companies.yaml"
    shipped.write_text("companies:\n  - name: Ghost\n")
    monkeypatch.setattr(scraper, "COMPANIES_FILE", shipped)
    monkeypatch.setattr(scraper, "OUT_DIR", tmp_path / "out")
    monkeypatch.setattr(scraper, "STATE_FILE", tmp_path / "s.json")
    monkeypatch.setattr(scraper, "DISCOVERY_CACHE", tmp_path / "c.json")
    stats = {"date": "d", "total": 0, "matched": 0, "new": 0, "companies_ok": 0, "problems": MIX, "seen": {}}
    monkeypatch.setattr(scraper, "run", lambda *a, **k: ([], stats))
    scraper.main(["--config", str(cfg)])
    out = capsys.readouterr().out
    assert "in your companies file" in out and "companies.yaml" not in out.split("Scanning")[1]


# ---- the same, through the real run() and fake job boards --------------------------
@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setattr(scraper.time, "sleep", lambda s: None)
    monkeypatch.setattr(scraper, "OUT_DIR", tmp_path / "out")
    monkeypatch.setattr(scraper, "STATE_FILE", tmp_path / "state" / "seen.json")
    monkeypatch.setattr(scraper, "DISCOVERY_CACHE", tmp_path / "state" / "ats_cache.json")
    (tmp_path / "state").mkdir()
    cfg = tmp_path / "config.yaml"
    cfg.write_text("positions: [engineer]\nmin_score: 0\nhome_locations: [london]\n"
                   "include_locations: [london]\n")
    return tmp_path, cfg


def fake_boards(monkeypatch, routes):
    sess = Session(routes)
    monkeypatch.setattr(scraper, "make_session", lambda: sess)
    return sess


def write_companies(tmp_path, entries):
    p = tmp_path / "companies.yaml"
    p.write_text(json.dumps({"companies": entries}))   # JSON is YAML
    return p


def test_real_run_lists_every_reason_under_its_own_heading(world, monkeypatch, capsys):
    tmp, cfg = world
    comps = write_companies(tmp, [
        {"name": "Ghost"},
        {"name": "Hollow"},
        {"name": "Pinned", "ats": "greenhouse", "slug": "pinned"},
        {"name": "Flaky", "ats": "greenhouse", "slug": "flaky"},
        {"name": "Fine", "ats": "greenhouse", "slug": "fine"},
    ])
    fake_boards(monkeypatch, {
        WK + "hollow": Resp(200, {"jobs": []}),
        GH + "pinned": Resp(404),
        GH + "flaky": Resp(503),
        GH + "fine": Resp(200, GH_PAYLOAD),
    })
    assert scraper.main(["--config", str(cfg), "--companies", str(comps)]) == 0
    out = capsys.readouterr().out
    assert "Ghost" in block_after(out, "had no public board found")
    assert "Hollow (workable:hollow)" in block_after(out, "only an empty board")
    assert "Pinned" in block_after(out, "pinned board that was not found")
    assert "Flaky" in block_after(out, "had a temporary error")
    assert "Fine" not in out.split("had no public board found", 1)[1].split("Report:")[0]
    assert "saved boards kept" not in out


def test_real_run_unexpected_reply_gets_its_own_heading(world, monkeypatch, capsys):
    tmp, cfg = world
    comps = write_companies(tmp, [{"name": "Odd", "ats": "greenhouse", "slug": "odd"}])
    fake_boards(monkeypatch, {})

    def boom(entry, cache, session, companies_file=None):
        raise KeyError("x")
    monkeypatch.setattr(scraper, "scrape_company", boom)
    scraper.main(["--config", str(cfg), "--companies", str(comps)])
    assert "Odd" in block_after(capsys.readouterr().out, "gave a reply the tool could not read")


# ---- --all -------------------------------------------------------------------------
NEWWORD = re.compile(r"\bnew\b", re.I)


def one_company(world, monkeypatch):
    tmp, cfg = world
    comps = write_companies(tmp, [{"name": "Fine", "ats": "greenhouse", "slug": "fine"},
                                  {"name": "Other", "ats": "greenhouse", "slug": "other"}])
    fake_boards(monkeypatch, {GH + "fine": Resp(200, GH_PAYLOAD), GH + "other": Resp(200, GH_PAYLOAD)})
    return tmp, cfg, comps


def test_all_never_creates_seen_json(world, monkeypatch, capsys):
    tmp, cfg, comps = one_company(world, monkeypatch)
    assert scraper.main(["--config", str(cfg), "--companies", str(comps), "--all"]) == 0
    assert not scraper.STATE_FILE.exists()


def test_all_leaves_an_existing_seen_json_byte_for_byte(world, monkeypatch, capsys):
    tmp, cfg, comps = one_company(world, monkeypatch)
    scraper.STATE_FILE.write_text('{"old|role|key": "2026-01-01"}\n')
    before = scraper.STATE_FILE.read_bytes()
    mtime = scraper.STATE_FILE.stat().st_mtime_ns
    scraper.main(["--config", str(cfg), "--companies", str(comps), "--all"])
    assert scraper.STATE_FILE.read_bytes() == before
    assert scraper.STATE_FILE.stat().st_mtime_ns == mtime
    assert list(scraper.STATE_FILE.parent.glob("seen.json*")) == [scraper.STATE_FILE]


def test_normal_run_still_records_seen(world, monkeypatch, capsys):
    tmp, cfg, comps = one_company(world, monkeypatch)
    scraper.main(["--config", str(cfg), "--companies", str(comps)])
    assert json.loads(scraper.STATE_FILE.read_text())


def test_normal_run_says_new_with_a_count(world, monkeypatch, capsys):
    tmp, cfg, comps = one_company(world, monkeypatch)
    scraper.main(["--config", str(cfg), "--companies", str(comps)])
    assert re.search(r"\d+ matching roles \(\d+ new\)", capsys.readouterr().out)


@pytest.mark.parametrize("extra", [[], ["--company", "Fine"], ["--company", "fine", "--positions", "engineer"]])
def test_all_output_has_no_new_wording_anywhere(world, monkeypatch, capsys, extra):
    tmp, cfg, comps = one_company(world, monkeypatch)
    scraper.main(["--config", str(cfg), "--companies", str(comps), "--all", *extra])
    out = capsys.readouterr().out
    assert "not recorded as seen" in out
    assert not NEWWORD.search(out), out
    assert "★" not in out   # the "new roles" list is skipped too


def test_all_with_company_that_matches_nothing_says_no_match(world, monkeypatch, capsys):
    tmp, cfg, comps = one_company(world, monkeypatch)
    assert scraper.main(["--config", str(cfg), "--companies", str(comps), "--all", "--company", "zzz"]) == 1
    assert not NEWWORD.search(capsys.readouterr().out.replace("No company matching", ""))


def test_all_run_with_problems_still_prints_blocks_and_no_new(world, monkeypatch, capsys):
    tmp, cfg = world
    comps = write_companies(tmp, [{"name": "Ghost"}])
    fake_boards(monkeypatch, {})
    scraper.main(["--config", str(cfg), "--companies", str(comps), "--all"])
    out = capsys.readouterr().out
    assert "Ghost" in block_after(out, "had no public board found")
    assert not NEWWORD.search(out)


def test_all_html_report_is_what_write_html_makes_from_the_same_jobs(world, monkeypatch, capsys):
    """Regression lock: the HTML report is built from the same jobs and shows NEW badges; since
    review R2 its summary line says "filters off" instead of "matching roles (N new)"."""
    tmp, cfg, comps = one_company(world, monkeypatch)
    scraper.main(["--config", str(cfg), "--companies", str(comps), "--all"])
    page = (scraper.OUT_DIR / "report.html").read_text(encoding="utf-8")
    assert "Real Engineer" in page and "badge>NEW<" in page
    assert "filters off" in page and "matching roles (" not in page
    assert (scraper.OUT_DIR / "jobs.csv").exists()


# ---- file naming in per-company notes and "No positions set" --------------------------
def no_positions(monkeypatch, tmp_path, argv, env=None):
    shipped = tmp_path / "config.yaml"
    # M1-14 C4: a shipped settings file must now hold every key the scan needs
    keys = "".join(f"{k}: []\n" for k in scraper.REQUIRED_KEYS if k != "weights") + "weights: {}\n"
    shipped.write_text("positions: []\n" + keys)
    monkeypatch.setattr(scraper, "CONFIG_FILE", shipped)
    monkeypatch.setattr(scraper, "COMPANIES_FILE", tmp_path / "companies.yaml")
    (tmp_path / "companies.yaml").write_text("companies:\n  - name: Ghost\n")
    monkeypatch.delenv("POSITIONS", raising=False)
    for k, v in (env or {}).items():
        monkeypatch.setenv(k, v)
    return scraper.main(argv)


def test_no_positions_with_local_settings_file_names_no_file_the_user_did_not_use(tmp_path, monkeypatch, capsys):
    (tmp_path / "config.local.yaml").write_text("min_score: 1\n")
    assert no_positions(monkeypatch, tmp_path, []) == 1
    line = [l for l in capsys.readouterr().out.splitlines() if l.startswith("No positions set")][0]
    assert "config.local.yaml" not in line and "config.yaml" not in line
    assert "settings file" in line


def test_no_positions_with_no_local_file_names_no_file(tmp_path, monkeypatch, capsys):
    assert no_positions(monkeypatch, tmp_path, []) == 1
    line = [l for l in capsys.readouterr().out.splitlines() if l.startswith("No positions set")][0]
    assert ".yaml" not in line


def test_no_positions_with_config_names_exactly_the_path_given(tmp_path, monkeypatch, capsys):
    odd = tmp_path / "my settings (1).yaml"
    odd.write_text("positions: []\n")
    assert no_positions(monkeypatch, tmp_path, ["--config", str(odd)]) == 1
    line = [l for l in capsys.readouterr().out.splitlines() if l.startswith("No positions set")][0]
    assert str(odd) in line and "config.local.yaml" not in line


def test_no_positions_with_companies_flag_does_not_name_the_companies_file(tmp_path, monkeypatch, capsys):
    other = tmp_path / "list.yaml"
    other.write_text("companies:\n  - name: X\n")
    assert no_positions(monkeypatch, tmp_path, ["--companies", str(other)]) == 1
    line = [l for l in capsys.readouterr().out.splitlines() if l.startswith("No positions set")][0]
    assert "list.yaml" not in line and "config.local.yaml" not in line


@pytest.mark.parametrize("env", [{"POSITIONS": ""}, {"POSITIONS": " , ,"}])
def test_no_positions_with_blank_env_is_still_the_generic_message(tmp_path, monkeypatch, capsys, env):
    assert no_positions(monkeypatch, tmp_path, [], env) == 1
    out = capsys.readouterr().out
    assert "No positions set" in out and "config.local.yaml" not in out


def test_positions_env_set_means_no_message_at_all(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(scraper, "run", lambda *a, **k: ([], {
        "date": "d", "total": 0, "matched": 0, "new": 0, "companies_ok": 0, "problems": [], "seen": {}}))
    monkeypatch.setattr(scraper, "OUT_DIR", tmp_path / "out")
    monkeypatch.setattr(scraper, "STATE_FILE", tmp_path / "s.json")
    monkeypatch.setattr(scraper, "DISCOVERY_CACHE", tmp_path / "c.json")
    assert no_positions(monkeypatch, tmp_path, [], {"POSITIONS": "backend"}) == 0
    assert "No positions set" not in capsys.readouterr().out


def test_no_positions_with_all_flag_runs_instead_of_complaining(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(scraper, "run", lambda *a, **k: ([], {
        "date": "d", "total": 0, "matched": 0, "new": 0, "companies_ok": 0, "problems": [], "seen": None}))
    monkeypatch.setattr(scraper, "OUT_DIR", tmp_path / "out")
    monkeypatch.setattr(scraper, "STATE_FILE", tmp_path / "s.json")
    monkeypatch.setattr(scraper, "DISCOVERY_CACHE", tmp_path / "c.json")
    assert no_positions(monkeypatch, tmp_path, ["--all"]) == 0
    assert "No positions set" not in capsys.readouterr().out


@pytest.mark.parametrize("entry", [{"name": "Acme"}, {"name": "Acme", "slugs": ["a1", "a2"]},
                                   {"name": "Acme", "ats": "lever"}])
def test_per_company_notes_never_name_a_shipped_file(entry):
    for routes in ({}, {WK + "acme": Resp(200, {"jobs": []}), GH + "acme": Resp(200, {"jobs": []})}):
        _, jobs, note = scraper.scrape_company(entry, {}, Session(routes))
        assert jobs is None
        assert "companies.yaml" not in note and "config" not in note and "local.yaml" not in note
        assert "your companies file" in note
