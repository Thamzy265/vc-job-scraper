"""M1-4 (tester): edge cases for 'an empty job-board account is not a match'.
Independent of tests/test_empty_boards.py. Replies are minimal shapes of the public board APIs
(Greenhouse/Ashby/Workable {"jobs": [...]}, Lever [...]). Requests are matched on the EXACT url
so slug 'acme' never matches 'acme-pay'; anything not routed is a clean 404."""
import json
import sys
from pathlib import Path

import pytest
import requests
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import scraper  # noqa: E402

URLS = {
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{}/jobs?content=true",
    "lever": "https://api.lever.co/v0/postings/{}?mode=json",
    "lever-eu": "https://api.eu.lever.co/v0/postings/{}?mode=json",
    "ashby": "https://api.ashbyhq.com/posting-api/job-board/{}?includeCompensation=true",
    "workable": "https://apply.workable.com/api/v1/widget/accounts/{}?details=true",
}
ORDER = ["greenhouse", "lever", "ashby", "workable"]   # FETCHERS order
CFG = yaml.safe_load((Path(scraper.ROOT) / "config.yaml").read_text())


def u(kind, slug):
    return URLS[kind].format(slug)


class Resp:
    def __init__(self, status, payload=None, bad_json=False):
        self.status_code, self._p, self._bad = status, payload, bad_json

    def json(self):
        if self._bad:
            raise ValueError("bad")
        return self._p


class Fake:
    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def get(self, url, **kw):
        self.calls.append(url)
        r = self.routes.get(url, Resp(404))
        if isinstance(r, Exception):
            raise r
        return r


EMPTY = Resp(200, {"jobs": []})
LV_EMPTY = Resp(200, [])
GOOD = {"greenhouse": Resp(200, {"jobs": [{"title": "Eng", "absolute_url": "https://g/1"}]}),
        "lever": Resp(200, [{"text": "Eng", "hostedUrl": "https://l/1", "categories": {}}]),
        "ashby": Resp(200, {"jobs": [{"title": "Eng", "jobUrl": "https://a/1"}]}),
        "workable": Resp(200, {"jobs": [{"title": "Eng", "url": "https://w/1"}]})}


def empty(kind):
    return LV_EMPTY if kind == "lever" else EMPTY


@pytest.fixture(autouse=True)
def sandbox(tmp_path, monkeypatch):
    monkeypatch.setattr(scraper.time, "sleep", lambda s: None)
    monkeypatch.setattr(scraper, "STATE_FILE", tmp_path / "seen.json")
    monkeypatch.setattr(scraper, "DISCOVERY_CACHE", tmp_path / "cache.json")
    monkeypatch.setattr(scraper, "OUT_DIR", tmp_path / "out")


def scrape(entry, routes, cache=None):
    cache = {} if cache is None else cache
    s = Fake(routes)
    return scraper.scrape_company(entry, cache, s), cache, s


def run(companies, routes):
    s = Fake(routes)
    jobs, stats = scraper.run(companies, CFG, apply_filters=False, session=s, quiet=True)
    return jobs, stats, s


def note_empty(where):
    return (f"no board with open roles found — empty board at {where}; "
            "pin ats/slug in your companies file if that is right")


# ---- discovery: order and identity ---------------------------------------------------
def test_first_empty_is_named_slug_outer_loop_ats_inner():
    # 'Acme Pay' -> slugs acmepay, acme-pay. Empty everywhere on the hyphen slug, and on
    # ashby for the first slug: slug is the outer loop, so ashby:acmepay is seen first.
    routes = {u("ashby", "acmepay"): EMPTY}
    routes.update({u(k, "acme-pay"): empty(k) for k in ORDER})
    (_, jobs, note), cache, _ = scrape({"name": "Acme Pay"}, routes)
    assert jobs is None and cache == {} and note == note_empty("ashby:acmepay")


def test_empty_on_first_slug_then_roles_on_hyphen_slug_is_saved():
    routes = {u("greenhouse", "acmepay"): EMPTY, u("workable", "acme-pay"): GOOD["workable"]}
    (_, jobs, note), cache, _ = scrape({"name": "Acme Pay"}, routes)
    assert jobs and note == "workable:acme-pay (discovered)"
    assert cache == {"Acme Pay": {"ats": "workable", "slug": "acme-pay"}}


def test_extra_slug_is_tried_first_and_empty_extra_does_not_stop_the_search():
    routes = {u("greenhouse", "pay"): EMPTY, u("ashby", "acmepay"): GOOD["ashby"]}
    (_, jobs, _), cache, s = scrape({"name": "Acme Pay", "slugs": ["pay"]}, routes)
    assert cache["Acme Pay"] == {"ats": "ashby", "slug": "acmepay"}
    assert s.calls[0] == u("greenhouse", "pay")


def test_empty_on_every_ats_and_slug_makes_exact_calls_and_saves_nothing(tmp_path):
    routes = {u(k, s): empty(k) for k in ORDER for s in ("acmepay", "acme-pay")}
    jobs, stats, s = run([{"name": "Acme Pay"}], routes)
    assert len(s.calls) == 8   # 2 slugs x 4 job systems; Lever [] is a clean answer: no EU call
    assert not any("eu.lever" in c for c in s.calls)
    assert stats["companies_ok"] == 0 and stats["problems"][0][1] == note_empty("greenhouse:acmepay")
    assert not scraper.DISCOVERY_CACHE.exists()


def test_nothing_answering_costs_slugs_times_systems_plus_lever_second_host():
    (_, jobs, note), cache, s = scrape({"name": "Acme Pay"}, {})
    assert note == "no public board found — pin ats/slug in your companies file"
    assert len(s.calls) == 2 * (1 + 2 + 1 + 1) and cache == {}


def test_duplicate_and_empty_slugs_are_not_called_twice():
    # extra slug equals the base slug; name with no usable characters has no slugs at all
    (_, _, _), _, s = scrape({"name": "Acme", "slugs": ["acme"]}, {})
    assert s.calls.count(u("greenhouse", "acme")) == 1
    (_, jobs, note), cache, s = scrape({"name": "!!!"}, {})
    assert jobs is None and s.calls == [] and note.startswith("no public board found")


# ---- what counts as empty -------------------------------------------------------------
def test_ashby_all_unlisted_is_empty_but_one_listed_job_is_a_match():
    allun = Resp(200, {"jobs": [{"title": "A", "isListed": False}, {"title": "B", "isListed": False}]})
    (_, jobs, note), cache, _ = scrape({"name": "Acme", "ats": "ashby"}, {u("ashby", "acme"): allun})
    assert jobs is None and cache == {} and "ashby:acme" in note
    one = Resp(200, {"jobs": [{"title": "A", "isListed": False}, {"title": "B", "jobUrl": "u"}]})
    (_, jobs, _), cache, _ = scrape({"name": "Acme", "ats": "ashby"}, {u("ashby", "acme"): one})
    assert [j.title for j in jobs] == ["B"] and cache["Acme"]["slug"] == "acme"


def test_mixed_malformed_entries_and_one_good_job_is_not_empty():
    mixed = Resp(200, {"jobs": [None, "junk", 5, {"title": "Good", "absolute_url": "u"}]})
    (_, jobs, _), cache, _ = scrape({"name": "Acme"}, {u("greenhouse", "acme"): mixed})
    assert [j.title for j in jobs] == ["Good"] and cache["Acme"]["ats"] == "greenhouse"


def test_lever_empty_on_first_host_is_clean_so_eu_host_is_not_asked():
    routes = {u("lever", "acme"): LV_EMPTY, u("lever-eu", "acme"): GOOD["lever"]}
    (_, jobs, note), cache, s = scrape({"name": "Acme", "ats": "lever"}, routes)
    assert jobs is None and cache == {} and note == note_empty("lever:acme")
    assert s.calls == [u("lever", "acme")]


def test_lever_not_found_on_us_then_empty_on_eu_is_an_empty_board():
    routes = {u("lever-eu", "acme"): LV_EMPTY}
    (_, jobs, note), cache, s = scrape({"name": "Acme", "ats": "lever"}, routes)
    assert jobs is None and cache == {} and note == note_empty("lever:acme")
    assert s.calls == [u("lever", "acme"), u("lever-eu", "acme")]


def test_lever_not_found_on_both_hosts_stays_not_found():
    (_, jobs, note), _, s = scrape({"name": "Acme", "ats": "lever"}, {})
    assert note.startswith("no public board found")
    assert s.calls == [u("lever", "acme"), u("lever-eu", "acme")]


def test_lever_roles_on_eu_after_us_not_found_are_saved():
    (_, jobs, note), cache, _ = scrape({"name": "Acme", "ats": "lever"},
                                       {u("lever-eu", "acme"): GOOD["lever"]})
    assert jobs and cache == {"Acme": {"ats": "lever", "slug": "acme"}}


# ---- saved boards ---------------------------------------------------------------------
def test_saved_empty_board_leaves_the_cache_file_byte_identical():
    raw = '{"Zed":{"slug":"zed","ats":"workable"},"Acme": {"slug": "acme", "ats": "ashby"}}'   # not what save_cache writes
    scraper.DISCOVERY_CACHE.write_text(raw)
    jobs, stats, s = run([{"name": "Acme"}], {u("ashby", "acme"): EMPTY})
    assert jobs == [] and stats["companies_ok"] == 1 and stats["problems"] == []
    assert s.calls == [u("ashby", "acme")]
    assert scraper.DISCOVERY_CACHE.read_text() == raw


def test_saved_board_with_roles_is_unchanged_and_not_rediscovered():
    raw = '{"Acme":{"ats":"workable","slug":"acme"}}'
    scraper.DISCOVERY_CACHE.write_text(raw)
    jobs, stats, s = run([{"name": "Acme"}], {u("workable", "acme"): GOOD["workable"],
                                              u("greenhouse", "acme"): GOOD["greenhouse"]})
    assert len(jobs) == 1 and s.calls == [u("workable", "acme")]
    assert scraper.DISCOVERY_CACHE.read_text() == raw


def test_saved_board_404_then_only_an_empty_candidate_keeps_the_old_entry():
    # OBSERVED: the old (now missing) cache entry is neither replaced by the empty board nor
    # removed; the company is reported as 'empty board', and the dead entry stays for next run.
    raw = '{"Acme":{"ats":"greenhouse","slug":"gone"}}'
    scraper.DISCOVERY_CACHE.write_text(raw)
    jobs, stats, s = run([{"name": "Acme"}], {u("ashby", "acme"): EMPTY})
    assert jobs == [] and stats["problems"] == [("Acme", note_empty("ashby:acme"))]
    assert s.calls[0] == u("greenhouse", "gone")
    assert scraper.DISCOVERY_CACHE.read_text() == raw


def test_saved_board_404_then_a_board_with_roles_replaces_the_entry():
    scraper.DISCOVERY_CACHE.write_text('{"Acme":{"ats":"greenhouse","slug":"gone"}}')
    jobs, stats, _ = run([{"name": "Acme"}], {u("greenhouse", "acme"): EMPTY,
                                              u("ashby", "acme"): GOOD["ashby"]})
    assert len(jobs) == 1
    assert json.loads(scraper.DISCOVERY_CACHE.read_text()) == {"Acme": {"ats": "ashby", "slug": "acme"}}


# ---- pinned boards --------------------------------------------------------------------
@pytest.mark.parametrize("ats", ORDER)
def test_pinned_empty_board_is_accepted_for_every_job_system(ats):
    (_, jobs, note), cache, s = scrape({"name": "Acme", "ats": ats, "slug": "acme-x"},
                                       {u(ats, "acme-x"): empty(ats)})
    assert jobs == [] and note == f"{ats}:acme-x" and cache == {}
    assert s.calls == [u(ats, "acme-x")]


def test_pinned_wins_over_a_saved_entry_for_a_different_board_and_leaves_it_alone():
    cache = {"Acme": {"ats": "greenhouse", "slug": "other"}}
    (_, jobs, note), cache, s = scrape({"name": "Acme", "ats": "workable", "slug": "acme"},
                                       {u("workable", "acme"): EMPTY,
                                        u("greenhouse", "other"): GOOD["greenhouse"]}, cache)
    assert jobs == [] and note == "workable:acme"
    assert cache == {"Acme": {"ats": "greenhouse", "slug": "other"}}
    assert s.calls == [u("workable", "acme")]


def test_pinned_404_is_not_found_and_does_not_discover():
    (_, jobs, note), cache, s = scrape({"name": "Acme", "ats": "workable", "slug": "acme"},
                                       {u("greenhouse", "acme"): GOOD["greenhouse"]})
    assert jobs is None and not note.startswith(scraper.TEMP_NOTE) and cache == {}
    assert s.calls == [u("workable", "acme")]


def test_ats_without_slug_calls_only_that_system_and_skips_empty():
    routes = {u("ashby", "acmepay"): EMPTY, u("ashby", "acme-pay"): GOOD["ashby"],
              u("greenhouse", "acmepay"): GOOD["greenhouse"]}
    (_, jobs, _), cache, s = scrape({"name": "Acme Pay", "ats": "ashby"}, routes)
    assert cache == {"Acme Pay": {"ats": "ashby", "slug": "acme-pay"}}
    assert s.calls == [u("ashby", "acmepay"), u("ashby", "acme-pay")]


# ---- failure interplay (M1-7 rules must still hold) -----------------------------------
def test_failure_then_would_be_roles_stops_with_exactly_that_guess_attempts():
    routes = {u("greenhouse", "acmepay"): Resp(503), u("ashby", "acmepay"): GOOD["ashby"],
              u("workable", "acme-pay"): GOOD["workable"]}
    (_, jobs, note), cache, s = scrape({"name": "Acme Pay"}, routes)
    assert jobs is None and note.startswith(scraper.TEMP_NOTE) and cache == {}
    assert s.calls == [u("greenhouse", "acmepay")] * 3


def test_empty_then_failure_makes_exact_calls_and_saves_nothing():
    routes = {u("greenhouse", "acme"): EMPTY, u("lever", "acme"): Resp(500), u("ashby", "acme"): GOOD["ashby"]}
    (_, jobs, note), cache, s = scrape({"name": "Acme"}, routes)
    assert jobs is None and note.startswith(scraper.TEMP_NOTE) and "empty board" not in note
    assert cache == {}
    assert s.calls == [u("greenhouse", "acme")] + [u("lever", "acme")] * 3


def test_roles_found_before_a_failure_are_saved_and_later_guesses_never_called():
    routes = {u("lever", "acme"): GOOD["lever"], u("ashby", "acme"): Resp(503)}
    (_, jobs, note), cache, s = scrape({"name": "Acme"}, routes)
    assert jobs and cache == {"Acme": {"ats": "lever", "slug": "acme"}}
    assert s.calls == [u("greenhouse", "acme"), u("lever", "acme")]


LEVER_FAILS = {
    "5xx": Resp(503), "429": Resp(429), "timeout": requests.Timeout("slow"),
    "unreadable": Resp(200, bad_json=True), "not_a_list": Resp(200, {"x": 1}),
}


@pytest.mark.parametrize("how", list(LEVER_FAILS))
@pytest.mark.parametrize("mode", ["discovery", "saved", "pinned"])
def test_lever_first_host_failure_never_calls_the_eu_host(how, mode):
    routes = {u("lever", "acme"): LEVER_FAILS[how], u("lever-eu", "acme"): GOOD["lever"],
              u("ashby", "acme"): GOOD["ashby"]}
    entry = {"name": "Acme"}
    cache = {}
    if mode == "discovery":
        entry["ats"] = "lever"
    elif mode == "saved":
        cache = {"Acme": {"ats": "lever", "slug": "acme"}}
    else:
        entry.update(ats="lever", slug="acme")
    (_, jobs, note), cache_after, s = scrape(entry, routes, cache)
    assert jobs is None and note.startswith(scraper.TEMP_NOTE)
    assert not any("eu.lever" in c for c in s.calls)
    assert not any("ashbyhq" in c for c in s.calls)
    assert cache_after == cache


# ---- whole run and main() ---------------------------------------------------------------
def test_whole_run_mixed_outcomes(tmp_path):
    raw_saved = '{"SavedEmpty":{"slug":"se","ats":"workable"}, "SavedRoles":{"slug":"sr","ats":"lever"}}'
    scraper.DISCOVERY_CACHE.write_text(raw_saved)
    routes = {
        u("workable", "se"): EMPTY,
        u("lever", "sr"): GOOD["lever"],
        u("ashby", "pinnedempty"): EMPTY,
        u("greenhouse", "found"): GOOD["greenhouse"],
        u("workable", "emptyonly"): EMPTY, u("ashby", "emptyonly"): EMPTY,
        u("greenhouse", "flaky"): EMPTY, u("lever", "flaky"): Resp(500),
    }
    companies = [
        {"name": "SavedEmpty"}, {"name": "SavedRoles"},
        {"name": "PinnedEmpty", "ats": "ashby", "slug": "pinnedempty"},
        {"name": "Found"}, {"name": "EmptyOnly"}, {"name": "Flaky"}, {"name": "Nothing"},
    ]
    jobs, stats, _ = run(companies, routes)
    assert stats["companies_ok"] == 4        # saved-empty, saved-roles, pinned-empty, found
    assert stats["total"] == 2
    notes = dict(stats["problems"])
    assert set(notes) == {"EmptyOnly", "Flaky", "Nothing"}
    assert notes["EmptyOnly"] == note_empty("ashby:emptyonly")
    assert notes["Flaky"].startswith(scraper.TEMP_NOTE)
    assert notes["Nothing"].startswith("no public board found")
    cache = json.loads(scraper.DISCOVERY_CACHE.read_text())
    assert cache == {"SavedEmpty": {"slug": "se", "ats": "workable"},
                     "SavedRoles": {"slug": "sr", "ats": "lever"},
                     "Found": {"ats": "greenhouse", "slug": "found"}}


def _main(tmp_path, monkeypatch, companies, routes, capsys):
    (tmp_path / "companies.yaml").write_text(yaml.safe_dump({"companies": companies}, allow_unicode=True))
    monkeypatch.setattr(scraper, "make_session", lambda: Fake(routes))
    code = scraper.main(["--all", "--companies", str(tmp_path / "companies.yaml")])
    return code, capsys.readouterr().out


def test_main_groups_empty_board_under_not_found_plural_and_keeps_last_reports(tmp_path, monkeypatch, capsys):
    routes = {u("workable", "one"): EMPTY, u("ashby", "two"): EMPTY, u("greenhouse", "tmp"): Resp(503)}
    code, out = _main(tmp_path, monkeypatch,
                      [{"name": "One"}, {"name": "Two"}, {"name": "Tmp"}], routes, capsys)
    assert code == 1   # M1-14 C2: nothing readable and one error: exit 1, last reports kept
    assert "2 companies had only an empty board" in out
    assert "1 company had a temporary error" in out
    nf = out.split("had only an empty board")[1].split("temporary error")[0]
    assert "One (workable:one)" in nf and "Two (ashby:two)" in nf and "Tmp" not in nf
    assert not (tmp_path / "out" / "report.html").exists() and not (tmp_path / "out" / "jobs.csv").exists()


def test_main_company_with_odd_characters_and_empty_board_does_not_crash(tmp_path, monkeypatch, capsys):
    name = "Café & Co <b>x</b>"
    slug = scraper.slug_candidates(name, [])[0]
    routes = {u("greenhouse", slug): EMPTY}
    code, out = _main(tmp_path, monkeypatch, [{"name": name}], routes, capsys)
    assert code == 0 and "1 company had only an empty board" in out and name in out
    assert "temporary error" not in out
    assert (tmp_path / "out" / "report.html").exists()
