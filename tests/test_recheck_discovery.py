"""M1-14 re-check (tester), R5: the board search stops at the first reply that is too big.

A reply of more than MAX_REPLY_BYTES after unpacking ends the search for that company at once. The
company is reported as an error, and no board found after it is used or saved. Here the too-big reply
is put at every position of the guess order (each system for each name guess, the second Lever host
included), after every kind of earlier guess (missing, empty, redirected), for pinned and for saved
boards, and for a whole run with several companies.

Offline: a stub transport behind the real SafeSession, so a too-big reply really is read and refused.
"""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import scraper  # noqa: E402
from test_security_review import (clean_env, gh_job, ok, read_csv, redirect,  # noqa: E402,F401
                                  use_session, world, write_settings)
from test_security_review_edges import lenient_session  # noqa: E402

LIMIT = 2000
BIG = (200, {"Content-Type": "application/json"}, b"[" + b" " * (LIMIT + 500) + b"]")


@pytest.fixture(autouse=True)
def small_limit(clean_env, monkeypatch):
    monkeypatch.setattr(scraper, "MAX_REPLY_BYTES", LIMIT)
    monkeypatch.setattr(scraper.time, "sleep", lambda s: None)


def gh(slug):
    return f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true"


def lever(slug, eu=False):
    return f"https://api.{'eu.' if eu else ''}lever.co/v0/postings/{slug}?mode=json"


def ashby(slug):
    return f"https://api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true"


def workable(slug):
    return f"https://apply.workable.com/api/v1/widget/accounts/{slug}?details=true"


URLS = {"greenhouse": gh, "lever": lever, "ashby": ashby, "workable": workable}
ORDER = ["greenhouse", "lever", "ashby", "workable"]


def good_board(ats):
    """A board that would be found and saved, if the search ever got to it."""
    if ats == "greenhouse":
        body = {"jobs": [gh_job("Engineer", 1)]}
    elif ats == "lever":
        body = [{"text": "Engineer", "hostedUrl": "https://lv/1", "categories": {"location": "London"}}]
    elif ats == "ashby":
        body = {"jobs": [{"title": "Engineer", "jobUrl": "https://ab/1", "location": "London"}]}
    else:
        body = {"jobs": [{"title": "Engineer", "url": "https://wk/1", "city": "London"}]}
    return ok(json.dumps(body).encode())


EMPTY = {"greenhouse": ok(b'{"jobs": []}'), "lever": ok(b"[]"), "ashby": ok(b'{"jobs": []}'),
         "workable": ok(b'{"jobs": []}')}
ELSEWHERE = redirect("https://evil.test/board")


def guesses(slugs, before):
    """(ats, slug, url) in the order the search asks for them, when every guess so far gave `before`."""
    out = []
    for slug in slugs:
        for ats in ORDER:
            out.append((ats, slug, URLS[ats](slug)))
            if ats == "lever" and before == "missing":   # a clean "not found" goes on to the EU host
                out.append((ats, slug, lever(slug, eu=True)))
    return out


def reply_before(ats, kind):
    return {"missing": (404, {}, b""), "empty": EMPTY[ats], "redirect": ELSEWHERE}[kind]


def search(entry, routes, cache=None):
    session, adapter = lenient_session(dict(routes))
    cache = {} if cache is None else cache
    result = scraper.scrape_company(entry, cache, session)
    return result, [r.url for r in adapter.sent], cache


SLUGS = ["acmeinc", "acme-inc"]   # the two guesses for the name "Acme Inc"


# ==========================================================================
# 1. A too-big reply at every position, after every kind of earlier guess
# ==========================================================================
def _positions():
    for before in ("missing", "empty", "redirect"):
        for p in range(len(guesses(SLUGS, before))):
            yield before, p


@pytest.mark.parametrize("before,p", list(_positions()))
def test_r5_the_search_stops_at_a_too_big_reply_wherever_it_is(before, p):
    asked = guesses(SLUGS, before)
    routes = {}
    for i, (ats, _, url) in enumerate(asked):
        if i < p:
            routes[url] = reply_before(ats, before)
        elif i == p:
            routes[url] = BIG
        else:
            routes[url] = good_board(ats)   # a board that would be saved if the search went on
    other = {"Other": {"ats": "greenhouse", "slug": "other"}}
    (name, jobs, note), calls, cache = search({"name": "Acme Inc"}, routes, cache=dict(other))
    assert jobs is None
    assert scraper.is_error_note(note) and note.startswith(scraper.REFUSED_NOTE) and "larger than" in note, note
    assert "no public board" not in note and "empty board" not in note
    assert calls == [url for _, _, url in asked[:p + 1]], calls     # nothing was asked after the big reply
    assert cache == other                                          # and nothing was saved


@pytest.mark.parametrize("p", range(1, len(guesses(SLUGS, "missing"))))
def test_r5_a_board_found_just_before_the_too_big_position_is_used_and_saved_and_the_big_one_is_not_asked(p):
    asked = guesses(SLUGS, "missing")
    ats, slug, url = asked[p - 1]
    routes = {u: (404, {}, b"") for _, _, u in asked[:p - 1]}
    routes[url] = good_board(ats)
    routes[asked[p][2]] = BIG
    (_, jobs, note), calls, cache = search({"name": "Acme Inc"}, routes)
    assert jobs and cache == {"Acme Inc": {"ats": ats, "slug": slug}}
    assert calls[-1] == url and asked[p][2] not in calls


def test_r5_the_second_lever_host_that_is_too_big_ends_the_search_like_the_first():
    routes = {gh("acme"): (404, {}, b""), lever("acme"): (404, {}, b""), lever("acme", eu=True): BIG,
              ashby("acme"): good_board("ashby")}
    (_, jobs, note), calls, cache = search({"name": "Acme"}, routes)
    assert jobs is None and cache == {} and note.startswith(scraper.REFUSED_NOTE)
    assert calls == [gh("acme"), lever("acme"), lever("acme", eu=True)]


def test_r5_with_extra_slugs_and_one_system_the_first_too_big_slug_ends_the_search():
    routes = {ashby("x1"): BIG, ashby("x2"): good_board("ashby"), ashby("acme"): good_board("ashby")}
    (_, jobs, note), calls, cache = search({"name": "Acme", "ats": "ashby", "slugs": ["x1", "x2"]}, routes)
    assert jobs is None and cache == {} and scraper.is_error_note(note)
    assert calls == [ashby("x1")]


def test_r5_an_empty_board_met_before_the_too_big_one_does_not_change_the_note():
    routes = {gh("acme"): EMPTY["greenhouse"], lever("acme"): BIG}
    (_, jobs, note), calls, _ = search({"name": "Acme"}, routes)
    assert jobs is None and note.startswith(scraper.REFUSED_NOTE) and "empty board" not in note


def test_r5_the_note_does_not_name_the_board_or_the_address_it_failed_on():
    routes = {gh("acme"): BIG}
    (_, _, note), _, _ = search({"name": "Acme"}, routes)
    assert "http" not in note and "boards-api" not in note


def test_r5_a_temporary_error_before_the_big_reply_still_comes_first_and_is_not_the_refusal():
    routes = {gh("acme"): (503, {}, b""), lever("acme"): BIG}
    (_, jobs, note), calls, cache = search({"name": "Acme"}, routes)
    assert jobs is None and note.startswith(scraper.TEMP_NOTE) and cache == {}
    assert calls == [gh("acme")] * 3   # get_json tries a 5xx three times, then the search stops


# ==========================================================================
# 2. Pinned and saved boards that reply too big
# ==========================================================================
@pytest.mark.parametrize("ats", ORDER)
def test_a_pinned_board_that_replies_too_big_is_an_error_and_nothing_else_is_asked(ats):
    routes = {gh("acme"): good_board("greenhouse"), lever("acme"): good_board("lever")}
    routes[URLS[ats]("acme")] = BIG   # last, so that it wins when it is the same address as one above
    (_, jobs, note), calls, cache = search({"name": "Acme", "ats": ats, "slug": "acme"}, routes)
    assert jobs is None and cache == {}
    assert note.startswith(scraper.REFUSED_NOTE) and scraper.is_error_note(note) and "larger than" in note
    assert calls == [URLS[ats]("acme")]


@pytest.mark.parametrize("ats", ORDER)
def test_a_saved_board_that_replies_too_big_is_an_error_stays_saved_and_starts_no_new_search(ats):
    saved = {"Acme": {"ats": ats, "slug": "acme-old"}}
    routes = {gh("acme"): good_board("greenhouse"), gh("acme-old"): good_board("greenhouse"),
              lever("acme"): good_board("lever")}
    routes[URLS[ats]("acme-old")] = BIG
    (_, jobs, note), calls, cache = search({"name": "Acme"}, routes, cache={"Acme": dict(saved["Acme"])})
    assert jobs is None and cache == saved
    assert note.startswith(scraper.REFUSED_NOTE) and "larger than" in note
    assert calls == [URLS[ats]("acme-old")]


def test_a_saved_lever_board_whose_second_host_is_too_big_is_an_error_and_stays_saved():
    saved = {"Acme": {"ats": "lever", "slug": "acme"}}
    routes = {lever("acme"): (404, {}, b""), lever("acme", eu=True): BIG, gh("acme"): good_board("greenhouse")}
    (_, jobs, note), calls, cache = search({"name": "Acme"}, routes, cache={"Acme": dict(saved["Acme"])})
    assert jobs is None and cache == saved and note.startswith(scraper.REFUSED_NOTE)
    assert calls == [lever("acme"), lever("acme", eu=True)]


def test_a_saved_board_that_is_gone_still_goes_on_to_a_new_search_which_a_big_reply_then_ends():
    """Not a regression of R5: a saved board that is simply missing (404) triggers a new search; the
    search ends at the first too-big reply and the old entry is neither used nor replaced."""
    routes = {gh("acme"): (404, {}, b""), lever("acme"): (404, {}, b""), lever("acme", eu=True): (404, {}, b""),
              ashby("acme"): BIG, workable("acme"): good_board("workable")}
    old = {"Acme": {"ats": "greenhouse", "slug": "acme"}}
    (_, jobs, note), calls, cache = search({"name": "Acme"}, routes, cache={"Acme": dict(old["Acme"])})
    assert jobs is None and cache == old and note.startswith(scraper.REFUSED_NOTE)
    assert workable("acme") not in calls


# ==========================================================================
# 3. A whole run: one company is too big, the others are scanned as usual
# ==========================================================================
def _run(world, monkeypatch, routes, companies, cache=None):
    session, adapter = lenient_session(dict(routes))
    use_session(monkeypatch, session)
    if cache is not None:
        (world / "state").mkdir(exist_ok=True)
        (world / "state" / "ats_cache.json").write_text(json.dumps(cache))
    args = write_settings(world, "companies:\n" + "".join(f"  - {{name: {c}}}\n" for c in companies))
    code = scraper.main(args)
    saved = world / "state" / "ats_cache.json"
    return code, adapter, (json.loads(saved.read_text()) if saved.exists() else None)


def test_a_run_saves_the_boards_of_the_other_companies_but_nothing_for_the_one_that_was_too_big(
        world, monkeypatch, capsys):
    routes = {gh("big"): BIG, ashby("big"): good_board("ashby"), lever("big"): good_board("lever"),
              gh("fine"): good_board("greenhouse")}
    code, adapter, saved = _run(world, monkeypatch, routes, ["Big", "Fine"])
    out = capsys.readouterr().out
    assert code == 0                                    # Fine gave a report
    assert saved == {"Fine": {"ats": "greenhouse", "slug": "fine"}}
    asked = [r.url for r in adapter.sent]
    assert ashby("big") not in asked and lever("big") not in asked
    assert "Big" in out and "refused" in out
    assert {r["company"] for r in read_csv(world / "out" / "jobs.csv")} == {"Fine"}


def test_a_run_keeps_a_saved_board_for_the_company_that_is_now_too_big_and_asks_nothing_else_for_it(
        world, monkeypatch, capsys):
    routes = {gh("big"): BIG, lever("big"): good_board("lever"), gh("fine"): good_board("greenhouse")}
    cache = {"Big": {"ats": "greenhouse", "slug": "big"}}
    code, adapter, saved = _run(world, monkeypatch, routes, ["Big", "Fine"], cache=cache)
    assert code == 0
    assert saved == {"Big": {"ats": "greenhouse", "slug": "big"}, "Fine": {"ats": "greenhouse", "slug": "fine"}}
    assert lever("big") not in [r.url for r in adapter.sent]


def test_a_run_where_only_the_big_company_is_listed_ends_with_an_error_and_keeps_the_last_report(
        world, monkeypatch, capsys):
    (world / "out").mkdir()
    (world / "out" / "report.html").write_text("LAST GOOD")
    routes = {gh("big"): BIG, lever("big"): good_board("lever")}
    code, adapter, saved = _run(world, monkeypatch, routes, ["Big"])
    assert code == 1
    assert (world / "out" / "report.html").read_text() == "LAST GOOD"
    assert not saved   # nothing saved: no cache file, or an empty one
    assert capsys.readouterr().err.count("last report and history were kept") == 1


def test_a_second_run_after_a_too_big_run_asks_the_same_questions_and_does_not_start_from_a_namesake(
        world, monkeypatch):
    routes = {gh("big"): BIG, lever("big"): good_board("lever")}
    first_code, adapter, saved = _run(world, monkeypatch, routes, ["Big"])
    asked_first = [r.url for r in adapter.sent]
    args = ["--config", str(world / "config.yaml"), "--companies", str(world / "companies.yaml")]
    second_code = scraper.main(args)   # the same session is still in place
    assert first_code == second_code == 1 and not saved
    assert asked_first == [gh("big")]
    assert [r.url for r in adapter.sent] == [gh("big"), gh("big")]
