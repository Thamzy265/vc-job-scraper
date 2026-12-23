"""M1-4: an empty job-board account is not a match during discovery."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import scraper  # noqa: E402
from test_board_outage import (  # noqa: E402,F401
    ASHBY, GH, GH_PAYLOAD, LEVER, LEVER_EU, LEVER_PAYLOAD, Resp, Session, no_sleep_no_state,
)

WK = "apply.workable.com/api/v1/widget/accounts/"
EMPTY = Resp(200, {"jobs": []})


def discover(entry, routes, cache=None):
    cache = {} if cache is None else cache
    s = Session(routes)
    return scraper.scrape_company(entry, cache, s), cache, s


def test_empty_board_is_skipped_and_a_later_guess_with_roles_is_saved():
    (name, jobs, note), cache, _ = discover(
        {"name": "Acme"},
        {GH + "acme": EMPTY, WK + "acme": Resp(200, {"jobs": [{"title": "Dev", "url": "u"}]})})
    assert jobs and jobs[0].source == "workable"
    assert cache["Acme"] == {"ats": "workable", "slug": "acme"}


def test_empty_board_alone_is_not_found_with_a_note_naming_it_and_saves_nothing():
    (name, jobs, note), cache, _ = discover({"name": "Revolut"}, {WK + "revolut": EMPTY})
    assert jobs is None and cache == {}
    assert note == ("no board with open roles found — empty board at workable:revolut; "
                    "pin ats/slug in your companies file if that is right")


@pytest.mark.parametrize("payload", [{"jobs": None}, {"jobs": []}])
def test_null_or_empty_jobs_is_an_empty_board(payload):
    (_, jobs, note), cache, _ = discover({"name": "Acme"}, {WK + "acme": Resp(200, payload)})
    assert jobs is None and cache == {} and "empty board at workable:acme" in note


def test_lever_empty_list_is_an_empty_board():
    (_, jobs, note), cache, _ = discover({"name": "Acme"}, {LEVER + "acme": Resp(200, [])})
    assert jobs is None and cache == {} and "empty board at lever:acme" in note


def test_board_whose_every_entry_is_malformed_or_unlisted_is_empty():
    (_, jobs, note), cache, _ = discover(
        {"name": "Acme"}, {ASHBY + "acme": Resp(200, {"jobs": [{"isListed": False}, "junk"]})})
    assert jobs is None and cache == {} and "empty board at ashby:acme" in note


def test_first_empty_board_is_the_one_named():
    (_, jobs, note), _, _ = discover(
        {"name": "Acme"}, {GH + "acme": EMPTY, WK + "acme": EMPTY})
    assert jobs is None
    assert note == ("no board with open roles found — empty board at greenhouse:acme; "
                    "pin ats/slug in your companies file if that is right")


def test_no_board_answering_keeps_the_old_note():
    (_, jobs, note), _, _ = discover({"name": "Nobody"}, {})
    assert jobs is None and note == "no public board found — pin ats/slug in your companies file"


def test_ats_without_slug_skips_empty_boards_too():
    (_, jobs, note), cache, _ = discover(
        {"name": "Acme", "ats": "workable", "slugs": ["a1", "a2"]},
        {WK + "a1": EMPTY, WK + "a2": Resp(200, {"jobs": [{"title": "Dev", "url": "u"}]})})
    assert jobs and cache["Acme"] == {"ats": "workable", "slug": "a2"}


def test_pinned_empty_board_is_accepted():
    (_, jobs, note), cache, _ = discover(
        {"name": "Acme", "ats": "workable", "slug": "acme"}, {WK + "acme": EMPTY})
    assert jobs == [] and note == "workable:acme" and cache == {}


def test_saved_empty_board_is_accepted_and_kept_without_rediscovery():
    cache = {"Acme": {"ats": "workable", "slug": "acme"}}
    (_, jobs, _), cache, s = discover({"name": "Acme"}, {WK + "acme": EMPTY}, cache)
    assert jobs == [] and cache == {"Acme": {"ats": "workable", "slug": "acme"}}
    assert len(s.calls) == 1


def test_empty_board_then_temporary_failure_is_a_temporary_error_and_saves_nothing():
    (_, jobs, note), cache, _ = discover(
        {"name": "Acme"}, {GH + "acme": EMPTY, ASHBY + "acme": Resp(503)})
    assert jobs is None and cache == {} and note.startswith(scraper.TEMP_NOTE)


def test_discovery_stops_at_the_first_temporary_failure():
    (_, jobs, note), cache, s = discover({"name": "Acme"}, {GH + "acme": Resp(503)})
    assert note.startswith(scraper.TEMP_NOTE) and cache == {}
    assert not any("acme-" in u for u in s.calls)
    assert not any(ASHBY in u or WK in u or LEVER in u for u in s.calls)


def test_lever_does_not_call_second_host_after_first_fails():
    s = Session({LEVER + "acme": Resp(503), LEVER_EU + "acme": Resp(200, LEVER_PAYLOAD)})
    with pytest.raises(scraper.FetchFailed):
        scraper.fetch_lever("acme", "Acme", "", s)
    assert not any(LEVER_EU in u for u in s.calls)


def test_lever_non_list_first_host_does_not_call_second_host():
    s = Session({LEVER + "acme": Resp(200, {"x": 1}), LEVER_EU + "acme": Resp(200, LEVER_PAYLOAD)})
    with pytest.raises(scraper.FetchFailed):
        scraper.fetch_lever("acme", "Acme", "", s)
    assert not any(LEVER_EU in u for u in s.calls)


def test_run_counts_empty_saved_board_as_ok_and_empty_discovery_as_a_problem(tmp_path):
    import json
    scraper.DISCOVERY_CACHE.write_text(json.dumps({"Saved": {"ats": "workable", "slug": "saved"}}))
    s = Session({WK + "saved": EMPTY, WK + "revolut": EMPTY})
    _, stats = scraper.run([{"name": "Saved"}, {"name": "Revolut"}], {"positions": ["x"]},
                           apply_filters=False, session=s, quiet=True)
    assert stats["companies_ok"] == 1
    assert [n for n, _ in stats["problems"]] == ["Revolut"]
    assert not scraper.TEMP_NOTE in stats["problems"][0][1]


def test_main_lists_an_empty_board_company_under_not_found_not_temporary(tmp_path, monkeypatch, capsys):
    import yaml as _y
    (tmp_path / "companies.yaml").write_text(_y.safe_dump({"companies": [{"name": "Revolut"}]}))
    monkeypatch.setattr(scraper, "OUT_DIR", tmp_path / "out")
    monkeypatch.setattr(scraper, "make_session", lambda: Session({WK + "revolut": EMPTY}))
    code = scraper.main(["--all", "--companies", str(tmp_path / "companies.yaml")])
    out = capsys.readouterr().out
    assert code == 0
    assert "1 company had only an empty board" in out and "Revolut (workable:revolut)" in out
    assert "temporary error" not in out
