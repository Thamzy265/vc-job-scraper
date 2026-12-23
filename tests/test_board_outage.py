"""M1-7: a temporary failure is not the same as 'board not found'."""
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
ASHBY = "api.ashbyhq.com/posting-api/job-board/"
LEVER = "api.lever.co/v0/postings/"
LEVER_EU = "api.eu.lever.co/v0/postings/"
ASHBY_PAYLOAD = {"jobs": [{"title": "Look-alike Engineer", "jobUrl": "https://x/1",
                           "location": "London"}]}
GH_PAYLOAD = {"jobs": [{"title": "Real Engineer", "absolute_url": "https://gh/1",
                        "location": {"name": "London"}}]}
LEVER_PAYLOAD = [{"text": "Lever Engineer", "hostedUrl": "https://lv/1", "categories": {}}]


class Resp:
    def __init__(self, status, payload=None, bad_json=False):
        self.status_code, self._p, self._bad = status, payload, bad_json

    def json(self):
        if self._bad:
            raise ValueError("not json")
        return self._p


class Session:
    """ROUTES maps a URL fragment to a Resp, or to an exception to raise.
    Longest fragment wins; anything unrouted is a clean 404."""

    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def get(self, url, **kw):
        self.calls.append(url)
        for frag in sorted(self.routes, key=len, reverse=True):
            if frag in url:
                r = self.routes[frag]
                if isinstance(r, Exception):
                    raise r
                return r
        return Resp(404)


@pytest.fixture(autouse=True)
def no_sleep_no_state(tmp_path, monkeypatch):
    monkeypatch.setattr(scraper.time, "sleep", lambda s: None)
    monkeypatch.setattr(scraper, "STATE_FILE", tmp_path / "seen.json")
    monkeypatch.setattr(scraper, "DISCOVERY_CACHE", tmp_path / "cache.json")


def write_cache(content: str):
    scraper.DISCOVERY_CACHE.write_text(content)


# ---- criterion 1: not found vs request failed ------------------------------
@pytest.mark.parametrize("status", [404, 400, 410])
def test_not_found_statuses_return_none(status):
    assert scraper.get_json("https://x", Session({"x": Resp(status)})) is None


@pytest.mark.parametrize("reply", [
    Resp(503), Resp(500), Resp(429), Resp(200, bad_json=True),
    requests.ConnectionError("down"), requests.Timeout("slow"),
])
def test_temporary_failures_raise_fetchfailed(reply):
    with pytest.raises(scraper.FetchFailed):
        scraper.get_json("https://x", Session({"x": reply}))


def test_retries_are_kept_at_three_attempts():
    s = Session({"x": Resp(503)})
    with pytest.raises(scraper.FetchFailed):
        scraper.get_json("https://x", s)
    assert len(s.calls) == 3


# ---- criteria 2 and 4: saved board fails ------------------------------------
def test_saved_board_503_keeps_cache_and_tries_nothing_else():
    raw = '{"Primer": {"ats": "greenhouse", "slug": "primer"}}'
    write_cache(raw)
    s = Session({GH + "primer": Resp(503), ASHBY + "primer": Resp(200, ASHBY_PAYLOAD)})
    jobs, stats = scraper.run([{"name": "Primer"}], CFG, apply_filters=False,
                              session=s, quiet=True)
    assert jobs == []
    assert [n for n, _ in stats["problems"]] == ["Primer"]
    assert stats["problems"][0][1].startswith(scraper.TEMP_NOTE)
    assert all(GH in u for u in s.calls)           # no other job system called
    assert scraper.DISCOVERY_CACHE.read_text() == raw   # file untouched


def test_saved_board_not_found_still_goes_to_discovery():
    write_cache('{"Primer": {"ats": "greenhouse", "slug": "primer"}}')
    s = Session({ASHBY + "primer": Resp(200, ASHBY_PAYLOAD)})
    jobs, stats = scraper.run([{"name": "Primer"}], CFG, apply_filters=False,
                              session=s, quiet=True)
    assert [j.title for j in jobs] == ["Look-alike Engineer"]
    assert json.loads(scraper.DISCOVERY_CACHE.read_text())["Primer"]["ats"] == "ashby"


def test_cache_not_rewritten_when_nothing_discovered():
    raw = '{"Primer":{"ats":"greenhouse","slug":"primer"}}'   # different formatting on purpose
    write_cache(raw)
    s = Session({GH + "primer": Resp(200, GH_PAYLOAD)})
    scraper.run([{"name": "Primer"}], CFG, apply_filters=False, session=s, quiet=True)
    assert scraper.DISCOVERY_CACHE.read_text() == raw


# ---- criterion 2: pinned board fails -----------------------------------------
def test_pinned_board_503_is_a_temporary_error():
    entry = {"name": "Primer", "ats": "greenhouse", "slug": "primer"}
    name, jobs, note = scraper.scrape_company(entry, {}, Session({GH + "primer": Resp(503)}))
    assert jobs is None and note.startswith(scraper.TEMP_NOTE)


def test_pinned_board_not_found_keeps_old_note():
    entry = {"name": "Primer", "ats": "greenhouse", "slug": "primer"}
    name, jobs, note = scraper.scrape_company(entry, {}, Session({}))
    assert jobs is None and note == "pinned board not found"


# ---- discovery -----------------------------------------------------------------
def test_discovery_hit_after_a_temporary_failure_is_not_accepted_or_saved():
    cache = {}
    s = Session({GH + "primer": Resp(503), ASHBY + "primer": Resp(200, ASHBY_PAYLOAD)})
    name, jobs, note = scraper.scrape_company({"name": "Primer"}, cache, s)
    assert jobs is None and note.startswith(scraper.TEMP_NOTE)
    assert cache == {}


def test_discovery_hit_before_any_failure_is_accepted_and_saved():
    cache = {}
    s = Session({GH + "primer": Resp(200, GH_PAYLOAD), ASHBY + "primer": Resp(503)})
    name, jobs, note = scraper.scrape_company({"name": "Primer"}, cache, s)
    assert [j.title for j in jobs] == ["Real Engineer"]
    assert cache == {"Primer": {"ats": "greenhouse", "slug": "primer"}}


def test_discovery_all_not_found_keeps_old_note():
    name, jobs, note = scraper.scrape_company({"name": "Ghost"}, {}, Session({}))
    assert jobs is None and note.startswith("no public board found")


# ---- lever's two hosts ----------------------------------------------------------
def test_lever_first_host_hit_skips_second():
    s = Session({LEVER + "acme": Resp(200, LEVER_PAYLOAD)})
    jobs = scraper.fetch_lever("acme", "Acme", "", s)
    assert [j.title for j in jobs] == ["Lever Engineer"]
    assert not any(LEVER_EU in u for u in s.calls)


def test_lever_first_host_not_found_second_hit_is_accepted():
    s = Session({LEVER_EU + "acme": Resp(200, LEVER_PAYLOAD)})
    assert scraper.fetch_lever("acme", "Acme", "", s) is not None


@pytest.mark.parametrize("first,second", [
    (Resp(503), Resp(200, LEVER_PAYLOAD)),
    (Resp(503), Resp(404)),
    (Resp(404), Resp(503)),
    (Resp(503), Resp(503)),
])
def test_lever_any_failure_without_a_first_host_hit_is_a_failure(first, second):
    s = Session({LEVER + "acme": first, LEVER_EU + "acme": second})
    with pytest.raises(scraper.FetchFailed):
        scraper.fetch_lever("acme", "Acme", "", s)


# ---- criterion 3: end-of-run message ----------------------------------------------
def test_main_reports_temporary_errors_separately(tmp_path, monkeypatch, capsys):
    cfg = tmp_path / "config.yaml"
    cfg.write_text("positions: [engineer]\n")
    comps = tmp_path / "companies.yaml"
    comps.write_text("companies:\n  - name: Ghost\n  - name: Primer\n")
    monkeypatch.setattr(scraper, "OUT_DIR", tmp_path / "out")
    stats = {"date": "2026-12-07", "total": 0, "matched": 0, "new": 0, "companies_ok": 0,
             "problems": [("Ghost", "no public board found — pin ats/slug in your companies file"),
                          ("Primer", scraper.TEMP_NOTE + " (saved board kept)")]}
    monkeypatch.setattr(scraper, "run", lambda *a, **k: ([], stats))
    scraper.main(["--config", str(cfg), "--companies", str(comps)])
    out = capsys.readouterr().out
    assert "1 company had no public board found" in out and "Ghost" in out
    assert "1 company had a temporary error" in out and "Primer" in out
    assert "try again later" in out
    # Primer must not sit under the 'no public board' advice
    not_found_part = out.split("temporary error")[0]
    assert "Primer" not in not_found_part


# ---- a 200 reply that cannot be read as a board is a failed request -----------------
WORKABLE = "apply.workable.com/api/v1/widget/accounts/"
WRONG_SHAPE = [
    ("greenhouse", GH, scraper.fetch_greenhouse, []),
    ("greenhouse", GH, scraper.fetch_greenhouse, {}),
    ("ashby", ASHBY, scraper.fetch_ashby, {}),
    ("ashby", ASHBY, scraper.fetch_ashby, []),
    ("workable", WORKABLE, scraper.fetch_workable, {}),
    ("workable", WORKABLE, scraper.fetch_workable, "oops"),
]


@pytest.mark.parametrize("ats,frag,fetch,payload", WRONG_SHAPE)
def test_wrong_shape_reply_raises_fetchfailed(ats, frag, fetch, payload):
    with pytest.raises(scraper.FetchFailed):
        fetch("p", "P", "", Session({frag + "p": Resp(200, payload)}))


@pytest.mark.parametrize("payload", [{}, {"jobs": []}, "oops", None])
def test_lever_non_list_reply_counts_as_a_failed_host(payload):
    s = Session({LEVER + "p": Resp(200, payload), LEVER_EU + "p": Resp(200, LEVER_PAYLOAD)})
    with pytest.raises(scraper.FetchFailed):
        scraper.fetch_lever("p", "P", "", s)


@pytest.mark.parametrize("payload", [{"jobs": []}, {"jobs": None}])
def test_empty_or_null_jobs_is_still_a_board_with_zero_roles(payload):
    assert scraper.fetch_greenhouse("p", "P", "", Session({GH + "p": Resp(200, payload)})) == []


def test_saved_greenhouse_board_answering_200_list_keeps_cache():
    raw = '{"P": {"ats": "greenhouse", "slug": "p"}}'
    write_cache(raw)
    s = Session({GH + "p": Resp(200, []), ASHBY + "p": Resp(200, ASHBY_PAYLOAD)})
    jobs, stats = scraper.run([{"name": "P"}], CFG, apply_filters=False, session=s, quiet=True)
    assert jobs == [] and stats["problems"][0][1].startswith(scraper.TEMP_NOTE)
    assert all(GH in u for u in s.calls)
    assert scraper.DISCOVERY_CACHE.read_text() == raw


def test_pinned_board_wrong_shape_is_a_temporary_error():
    entry = {"name": "P", "ats": "ashby", "slug": "p"}
    _, jobs, note = scraper.scrape_company(entry, {}, Session({ASHBY + "p": Resp(200, {})}))
    assert jobs is None and note.startswith(scraper.TEMP_NOTE)


def test_discovery_wrong_shape_guess_blocks_a_later_hit():
    cache = {}
    s = Session({GH + "p": Resp(200, []), ASHBY + "p": Resp(200, ASHBY_PAYLOAD)})
    _, jobs, note = scraper.scrape_company({"name": "P"}, cache, s)
    assert jobs is None and note.startswith(scraper.TEMP_NOTE) and cache == {}
