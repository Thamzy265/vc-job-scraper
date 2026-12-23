"""M1-7 (tester): edge cases around 'temporary failure vs board not found'.
Fixtures are minimal shapes of the public board replies (Greenhouse {"jobs": [...]},
Lever [...], Ashby {"jobs": [...]}, Workable {"jobs": [...]}), matching what the fetchers read."""
import json
import sys
from pathlib import Path

import pytest
import requests
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import scraper  # noqa: E402

CFG = yaml.safe_load((Path(scraper.ROOT) / "config.yaml").read_text())
GH = "boards-api.greenhouse.io/v1/boards/"
LV = "api.lever.co/v0/postings/"
LV_EU = "api.eu.lever.co/v0/postings/"
AS = "api.ashbyhq.com/posting-api/job-board/"
WK = "apply.workable.com/api/v1/widget/accounts/"
GH_OK = {"jobs": [{"title": "GH Engineer", "absolute_url": "https://gh/1", "location": {"name": "London"}}]}
AS_OK = {"jobs": [{"title": "Ashby Engineer", "jobUrl": "https://as/1", "location": "London"}]}
WK_OK = {"jobs": [{"title": "WK Engineer", "url": "https://wk/1", "city": "London"}]}
LV_OK = [{"text": "Lever Engineer", "hostedUrl": "https://lv/1", "categories": {}}]


class Resp:
    def __init__(self, status, payload=None, bad_json=False):
        self.status_code, self._p, self._bad = status, payload, bad_json

    def json(self):
        if self._bad:
            raise ValueError("bad")
        return self._p


class Session:
    """routes: fragment -> Resp | Exception | list of those (consumed in order, last repeats).
    Longest fragment wins; unrouted is a clean 404."""

    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def get(self, url, **kw):
        self.calls.append(url)
        for frag in sorted(self.routes, key=len, reverse=True):
            if frag in url:
                r = self.routes[frag]
                if isinstance(r, list):
                    r = r.pop(0) if len(r) > 1 else r[0]
                if isinstance(r, Exception):
                    raise r
                return r
        return Resp(404)


@pytest.fixture(autouse=True)
def sandbox(tmp_path, monkeypatch):
    monkeypatch.setattr(scraper.time, "sleep", lambda s: None)
    monkeypatch.setattr(scraper, "STATE_FILE", tmp_path / "seen.json")
    monkeypatch.setattr(scraper, "DISCOVERY_CACHE", tmp_path / "cache.json")
    monkeypatch.setattr(scraper, "OUT_DIR", tmp_path / "out")


def run(companies, session):
    return scraper.run(companies, CFG, apply_filters=False, session=session, quiet=True)


# ---- get_json: flaky sequences ------------------------------------------------
@pytest.mark.parametrize("seq", [
    [Resp(503), Resp(503), Resp(200, {"a": 1})],
    [Resp(429), Resp(200, {"a": 1})],
    [requests.Timeout("slow"), Resp(200, {"a": 1})],
    [requests.ConnectionError("x"), Resp(500), Resp(200, {"a": 1})],
])
def test_recovering_within_three_attempts_succeeds(seq):
    n = len(seq)
    s = Session({"x": seq})
    assert scraper.get_json("https://x", s) == {"a": 1}
    assert len(s.calls) == n


def test_fourth_attempt_is_never_made():
    s = Session({"x": [Resp(503), Resp(503), Resp(503), Resp(200, {"a": 1})]})
    with pytest.raises(scraper.FetchFailed):
        scraper.get_json("https://x", s)
    assert len(s.calls) == 3


def test_429_sleeps_longer_but_only_between_attempts(monkeypatch):
    sleeps = []
    monkeypatch.setattr(scraper.time, "sleep", sleeps.append)
    with pytest.raises(scraper.FetchFailed):
        scraper.get_json("https://x", Session({"x": Resp(429)}))
    assert len(sleeps) <= 3 and all(x > 0 for x in sleeps)


@pytest.mark.parametrize("status", [401, 403, 500, 502, 504, 301, 302, 418])
def test_other_statuses_are_temporary_not_not_found(status):
    with pytest.raises(scraper.FetchFailed):
        scraper.get_json("https://x", Session({"x": Resp(status)}))


@pytest.mark.parametrize("status", [401, 403, 502, 504, 302])
def test_other_statuses_on_saved_board_never_move_it(status):
    raw = '{"Primer": {"ats": "greenhouse", "slug": "primer"}}'
    scraper.DISCOVERY_CACHE.write_text(raw)
    s = Session({GH + "primer": Resp(status), AS + "primer": Resp(200, AS_OK)})
    jobs, stats = run([{"name": "Primer"}], s)
    assert stats["problems"][0][1].startswith(scraper.TEMP_NOTE)
    assert all(GH in u for u in s.calls)
    assert scraper.DISCOVERY_CACHE.read_text() == raw


def test_unreadable_200_is_a_failure_for_saved_board():
    reply = Resp(200, bad_json=True)   # HTML or empty body: .json() raises ValueError
    raw = '{"Primer": {"ats": "ashby", "slug": "primer"}}'
    scraper.DISCOVERY_CACHE.write_text(raw)
    s = Session({AS + "primer": reply, GH + "primer": Resp(200, GH_OK)})
    jobs, stats = run([{"name": "Primer"}], s)
    assert stats["problems"][0][1].startswith(scraper.TEMP_NOTE)
    assert scraper.DISCOVERY_CACHE.read_text() == raw


# ---- saved board, each job system ----------------------------------------------
@pytest.mark.parametrize("ats,frag,ok", [
    ("greenhouse", GH, GH_OK), ("ashby", AS, AS_OK), ("workable", WK, WK_OK),
])
@pytest.mark.parametrize("fail", [Resp(503), Resp(429), requests.Timeout("t"), Resp(200, bad_json=True)])
def test_saved_board_failure_per_job_system(ats, frag, ok, fail):
    raw = json.dumps({"Primer": {"ats": ats, "slug": "primer"}})
    scraper.DISCOVERY_CACHE.write_text(raw)
    routes = {GH + "primer": Resp(200, GH_OK), LV + "primer": Resp(200, LV_OK),
              AS + "primer": Resp(200, AS_OK), WK + "primer": Resp(200, WK_OK)}
    routes[frag + "primer"] = fail
    s = Session(routes)
    jobs, stats = run([{"name": "Primer"}], s)
    assert jobs == [] and len(stats["problems"]) == 1
    assert stats["problems"][0][1].startswith(scraper.TEMP_NOTE)
    assert all(frag in u for u in s.calls)
    assert scraper.DISCOVERY_CACHE.read_text() == raw


@pytest.mark.parametrize("first,second", [
    (Resp(503), Resp(200, LV_OK)),      # first host down, second answers
    (Resp(200, LV_OK), Resp(503)),      # first host hit: second is never needed
])
def test_saved_lever_board_one_host_fails(first, second):
    raw = '{"Primer": {"ats": "lever", "slug": "primer"}}'
    scraper.DISCOVERY_CACHE.write_text(raw)
    s = Session({LV + "primer": first, LV_EU + "primer": second,
                 GH + "primer": Resp(200, GH_OK), AS + "primer": Resp(200, AS_OK)})
    jobs, stats = run([{"name": "Primer"}], s)
    assert not any(GH in u or AS in u for u in s.calls)
    assert scraper.DISCOVERY_CACHE.read_text() == raw
    if first.status_code == 503:
        assert jobs == [] and stats["problems"][0][1].startswith(scraper.TEMP_NOTE)
    else:
        assert [j.title for j in jobs] == ["Lever Engineer"] and stats["problems"] == []


def test_lever_first_host_recovers_on_retry_then_hits():
    s = Session({LV + "acme": [Resp(503), Resp(200, LV_OK)]})
    assert scraper.fetch_lever("acme", "Acme", "", s) is not None


def test_lever_first_host_wrong_shape_then_second_host_hit():
    s = Session({LV + "acme": Resp(200, {"ok": False}), LV_EU + "acme": Resp(200, LV_OK)})
    # M1-7 decision: a reply that cannot be read as a board is a failed host
    with pytest.raises(scraper.FetchFailed):
        scraper.fetch_lever("acme", "Acme", "", s)


def test_lever_network_error_on_either_host_is_a_failure():
    s = Session({LV + "acme": Resp(404), LV_EU + "acme": requests.ConnectionError("x")})
    with pytest.raises(scraper.FetchFailed):
        scraper.fetch_lever("acme", "Acme", "", s)


# ---- pinned boards ---------------------------------------------------------------
@pytest.mark.parametrize("ats,frag", [("greenhouse", GH), ("lever", LV), ("ashby", AS), ("workable", WK)])
def test_pinned_board_failure_per_job_system(ats, frag):
    entry = {"name": "Primer", "ats": ats, "slug": "primer"}
    s = Session({frag: Resp(503), GH: Resp(200, GH_OK), AS: Resp(200, AS_OK)} if frag not in (GH, AS)
                else {frag: Resp(503)})
    cache = {}
    name, jobs, note = scraper.scrape_company(entry, cache, s)
    assert jobs is None and "pinned board kept" in note and note.startswith(scraper.TEMP_NOTE)
    assert cache == {}
    assert not any(GH in u or AS in u for u in s.calls if frag not in (GH, AS))
    assert all(frag in u or LV_EU in u for u in s.calls)


def test_pinned_board_failure_ignores_a_saved_entry_and_does_not_change_it():
    cache = {"Primer": {"ats": "ashby", "slug": "old"}}
    entry = {"name": "Primer", "ats": "greenhouse", "slug": "primer"}
    s = Session({GH + "primer": Resp(503), AS + "old": Resp(200, AS_OK)})
    name, jobs, note = scraper.scrape_company(entry, cache, s)
    assert jobs is None and cache == {"Primer": {"ats": "ashby", "slug": "old"}}
    assert not any(AS in u for u in s.calls)


def test_ats_without_slug_is_discovery_limited_to_that_ats():
    s = Session({AS + "primer": Resp(200, AS_OK), GH + "primer": Resp(200, GH_OK)})
    cache = {}
    name, jobs, note = scraper.scrape_company({"name": "Primer", "ats": "ashby"}, cache, s)
    assert jobs and cache == {"Primer": {"ats": "ashby", "slug": "primer"}}
    assert not any(GH in u for u in s.calls)


def test_ats_without_slug_failure_then_variant_hit_is_not_accepted():
    s = Session({AS + "primerlabs": Resp(503), AS + "primer-labs": Resp(200, AS_OK)})
    cache = {}
    name, jobs, note = scraper.scrape_company({"name": "Primer Labs", "ats": "ashby"}, cache, s)
    assert jobs is None and note.startswith(scraper.TEMP_NOTE) and cache == {}


# ---- discovery order -------------------------------------------------------------
def test_failure_on_the_very_first_guess_blocks_a_later_hit():
    s = Session({GH + "primerlabs": Resp(503), WK + "primerlabs": Resp(200, WK_OK)})
    cache = {}
    name, jobs, note = scraper.scrape_company({"name": "Primer Labs"}, cache, s)
    assert jobs is None and note.startswith(scraper.TEMP_NOTE) and cache == {}


def test_failure_on_the_last_guess_after_only_not_founds_is_still_temporary():
    s = Session({WK + "primer-labs": Resp(503)})
    cache = {}
    name, jobs, note = scraper.scrape_company({"name": "Primer Labs"}, cache, s)
    assert jobs is None and note.startswith(scraper.TEMP_NOTE) and cache == {}


def test_failure_on_a_middle_guess_then_hyphen_variant_hit_is_not_saved():
    s = Session({AS + "primerlabs": Resp(503), GH + "primer-labs": Resp(200, GH_OK)})
    cache = {}
    name, jobs, note = scraper.scrape_company({"name": "Primer Labs"}, cache, s)
    assert jobs is None and cache == {}


def test_hit_on_first_slug_wins_even_if_later_guesses_would_fail():
    s = Session({GH + "primerlabs": Resp(200, GH_OK), AS + "primer-labs": Resp(503)})
    cache = {}
    name, jobs, note = scraper.scrape_company({"name": "Primer Labs"}, cache, s)
    assert jobs and cache == {"Primer Labs": {"ats": "greenhouse", "slug": "primerlabs"}}
    assert not any("primer-labs" in u for u in s.calls)


def test_extra_slug_is_tried_first_and_a_failure_there_blocks_later_hits():
    s = Session({GH + "custom": Resp(503), GH + "primerlabs": Resp(200, GH_OK)})
    cache = {}
    name, jobs, note = scraper.scrape_company({"name": "Primer Labs", "slugs": ["custom"]}, cache, s)
    assert jobs is None and note.startswith(scraper.TEMP_NOTE) and cache == {}


def test_saved_not_found_then_discovery_failure_keeps_the_old_entry():
    cache = {"Primer": {"ats": "greenhouse", "slug": "primer"}}
    s = Session({AS + "primer": Resp(503), WK + "primer": Resp(200, WK_OK)})
    name, jobs, note = scraper.scrape_company({"name": "Primer"}, cache, s)
    assert jobs is None and note.startswith(scraper.TEMP_NOTE)
    assert cache == {"Primer": {"ats": "greenhouse", "slug": "primer"}}


def test_temp_error_never_reads_as_no_public_board():
    s = Session({GH + "primer": Resp(503)})
    _, _, note = scraper.scrape_company({"name": "Primer"}, {}, s)
    assert "no public board" not in note


# ---- many companies in one run ---------------------------------------------------
def test_mixed_run_counts_cache_and_isolation():
    scraper.DISCOVERY_CACHE.write_text(json.dumps({
        "Down": {"ats": "greenhouse", "slug": "down"},
        "Fine": {"ats": "ashby", "slug": "fine"},
    }))
    s = Session({GH + "down": Resp(503), AS + "fine": Resp(200, AS_OK),
                 GH + "newco": Resp(200, GH_OK), WK + "pinned": Resp(200, WK_OK),
                 AS + "pinnedbad": Resp(500)})
    companies = [
        {"name": "Down"}, {"name": "Fine"}, {"name": "NewCo"}, {"name": "Ghost"},
        {"name": "Pinned", "ats": "workable", "slug": "pinned"},
        {"name": "PinnedBad", "ats": "ashby", "slug": "pinnedbad"},
    ]
    jobs, stats = run(companies, s)
    probs = dict(stats["problems"])
    assert set(probs) == {"Down", "Ghost", "PinnedBad"}
    assert probs["Down"].startswith(scraper.TEMP_NOTE)
    assert probs["PinnedBad"].startswith(scraper.TEMP_NOTE)
    assert probs["Ghost"].startswith("no public board found")
    assert stats["companies_ok"] == 3 and len(jobs) == 3
    saved = json.loads(scraper.DISCOVERY_CACHE.read_text())
    assert saved["Down"] == {"ats": "greenhouse", "slug": "down"}
    assert saved["Fine"] == {"ats": "ashby", "slug": "fine"}
    assert saved["NewCo"] == {"ats": "greenhouse", "slug": "newco"}
    assert "Ghost" not in saved and "PinnedBad" not in saved


def test_many_failing_companies_across_threads_keep_every_cache_entry():
    names = [f"Co{i}" for i in range(40)]
    scraper.DISCOVERY_CACHE.write_text(json.dumps(
        {n: {"ats": "greenhouse", "slug": n.lower()} for n in names}))
    before = scraper.DISCOVERY_CACHE.read_text()
    s = Session({GH: Resp(503), AS: Resp(200, AS_OK)})
    jobs, stats = run([{"name": n} for n in names], s)
    assert len(stats["problems"]) == 40 and stats["companies_ok"] == 0
    assert scraper.DISCOVERY_CACHE.read_text() == before
    assert not any(AS in u for u in s.calls)


def test_cache_untouched_when_only_failures_and_no_file_exists():
    s = Session({GH: Resp(503)})
    run([{"name": "Primer"}], s)
    assert not scraper.DISCOVERY_CACHE.exists()


def test_cache_written_when_new_board_found_alongside_a_failure():
    s = Session({GH + "down": Resp(503), GH + "newco": Resp(200, GH_OK)})
    scraper.DISCOVERY_CACHE.write_text('{"Down": {"ats": "greenhouse", "slug": "down"}}')
    run([{"name": "Down"}, {"name": "NewCo"}], s)
    saved = json.loads(scraper.DISCOVERY_CACHE.read_text())
    assert set(saved) == {"Down", "NewCo"}


# ---- the generic guard in run() ----------------------------------------------------
def test_unexpected_exception_is_unexpected_reply_not_temporary(monkeypatch):
    def boom(entry, cache, session, companies_file=None):
        if entry["name"] == "Bad":
            raise KeyError("x")
        return entry["name"], [], "ok"
    monkeypatch.setattr(scraper, "scrape_company", boom)
    jobs, stats = run([{"name": "Bad"}, {"name": "Good"}], Session({}))
    assert stats["problems"] == [("Bad", "unexpected reply (KeyError)")]
    assert not stats["problems"][0][1].startswith(scraper.TEMP_NOTE)
    assert stats["companies_ok"] == 1


def test_bad_cache_entry_is_unexpected_reply_and_fetchfailed_still_handled():
    scraper.DISCOVERY_CACHE.write_text(json.dumps({
        "Broken": {"ats": "nonesuch", "slug": "x"},
        "Down": {"ats": "greenhouse", "slug": "down"}}))
    s = Session({GH + "down": Resp(503)})
    jobs, stats = run([{"name": "Broken"}, {"name": "Down"}], s)
    probs = dict(stats["problems"])
    assert probs["Broken"] == "unexpected reply (KeyError)"
    assert probs["Down"].startswith(scraper.TEMP_NOTE)


# ---- main() output ------------------------------------------------------------------
def _main(tmp_path, monkeypatch, capsys, problems, ok_job=False):
    cfg = tmp_path / "config.yaml"
    cfg.write_text("positions: [engineer]\n")
    comps = tmp_path / "companies.yaml"
    comps.write_text("companies:\n  - name: A\n")
    jobs = []
    if ok_job:
        jobs = scraper.fetch_greenhouse("x", "Okay", "", Session({"x": Resp(200, GH_OK)}))
    stats = {"date": "2026-12-07", "total": len(jobs), "matched": len(jobs), "new": 0,
             "companies_ok": 1 if ok_job else 0, "problems": problems}
    monkeypatch.setattr(scraper, "run", lambda *a, **k: (jobs, stats))
    code = scraper.main(["--config", str(cfg), "--companies", str(comps)])
    return code, capsys.readouterr().out


NF = "no public board found — pin ats/slug in companies.yaml"
TMP = scraper.TEMP_NOTE + " (saved board kept)"


def test_main_only_temporary_errors(tmp_path, monkeypatch, capsys):
    code, out = _main(tmp_path, monkeypatch, capsys, [("P1", TMP), ("P2", TMP)])
    assert code == 1   # M1-14 C2: no board could be read because of errors
    assert "2 companies had a temporary error" in out and "P1, P2" in out or "P2, P1" in out
    assert "had no public board found" not in out
    assert "pin their ats/slug" not in out


def test_main_only_not_found(tmp_path, monkeypatch, capsys):
    code, out = _main(tmp_path, monkeypatch, capsys, [("G1", NF)])
    assert code == 0
    assert "1 company had no public board found" in out and "G1" in out
    assert "temporary error" not in out


def test_main_both_groups_are_separate_and_plural(tmp_path, monkeypatch, capsys):
    code, out = _main(tmp_path, monkeypatch, capsys,
                      [("G1", NF), ("G2", NF), ("P1", TMP)])
    assert code == 1   # M1-14 C2: no board could be read, and one problem is an error
    assert "2 companies had no public board found" in out
    assert "1 company had a temporary error" in out
    nf_part, tmp_part = out.split("1 company had a temporary error")
    assert "G1" in nf_part and "G2" in nf_part and "P1" not in nf_part
    assert "P1" in tmp_part and "G1" not in tmp_part


def test_main_no_problems_prints_neither_group(tmp_path, monkeypatch, capsys):
    code, out = _main(tmp_path, monkeypatch, capsys, [], ok_job=True)
    assert code == 0
    assert "temporary error" not in out and "no public board" not in out


def test_main_unexpected_reply_is_listed_with_not_found_not_as_temporary(tmp_path, monkeypatch, capsys):
    code, out = _main(tmp_path, monkeypatch, capsys, [("X", "unexpected reply (KeyError)")])
    assert "temporary error" not in out


def test_main_real_run_with_outage_writes_reports_for_working_companies(tmp_path, monkeypatch, capsys):
    cfg = tmp_path / "config.yaml"
    cfg.write_text("positions: [engineer]\n")
    cfg.write_text((Path(scraper.ROOT) / "config.yaml").read_text())
    comps = tmp_path / "companies.yaml"
    comps.write_text("companies:\n  - name: Down\n  - name: Fine\n  - name: Ghost\n")
    scraper.DISCOVERY_CACHE.write_text(json.dumps({"Down": {"ats": "greenhouse", "slug": "down"}}))
    s = Session({GH + "down": Resp(503), GH + "fine": Resp(200, GH_OK), AS + "down": Resp(200, AS_OK)})
    monkeypatch.setattr(scraper, "make_session", lambda: s)
    code = scraper.main(["--config", str(cfg), "--companies", str(comps), "--all"])
    out = capsys.readouterr().out
    assert code == 0
    assert "1 company had a temporary error" in out and "Down" in out.split("1 company had a temporary error")[1]
    assert "1 company had no public board found" in out
    assert "GH Engineer" in (tmp_path / "out" / "jobs.csv").read_text()
    assert (tmp_path / "out" / "report.html").exists()
    assert json.loads(scraper.DISCOVERY_CACHE.read_text())["Down"]["ats"] == "greenhouse"
