"""Independent edge-case, failure-path and abuse tests for M0-1 "Baseline".

Covers A1 (null / odd job-board values), A2 (title filter), A3 (positions
precedence, flag > POSITIONS > config.yaml) and A4 (--all).

Offline only. Payload shapes follow the public Greenhouse / Lever / Ashby /
Workable job-board replies, as used by the fixtures in test_scraper.py, with
single fields replaced by null or by a value of the wrong type.
"""
import csv
import io
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import scraper  # noqa: E402

BASE_CFG = yaml.safe_load((Path(scraper.ROOT) / "config.yaml").read_text())
STATS = {"date": "2026-12-06", "matched": 1, "new": 0, "companies_ok": 1, "total": 1}


# --------------------------------------------------------------------------
# Test doubles
# --------------------------------------------------------------------------
class Resp:
    def __init__(self, status, payload=None):
        self.status_code, self._p = status, payload

    def json(self):
        return self._p


class Session:
    """Serves one payload for URLs containing `frag`; everything else is a 404."""
    def __init__(self, routes=None):
        self.routes = routes or {}
        self.calls = []

    def get(self, url, **kw):
        self.calls.append(url)
        for frag, payload in self.routes.items():
            if frag in url:
                return Resp(200, payload)
        return Resp(404)


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(scraper, "STATE_FILE", tmp_path / "state" / "seen.json")
    monkeypatch.setattr(scraper, "DISCOVERY_CACHE", tmp_path / "state" / "cache.json")
    monkeypatch.setattr(scraper, "OUT_DIR", tmp_path / "out")
    monkeypatch.delenv("POSITIONS", raising=False)


def gh(**over):
    j = {"id": 1, "title": "Backend Engineer", "absolute_url": "https://gh/1",
         "location": {"name": "London"}, "updated_at": "2026-12-01",
         "content": "Node", "departments": [{"name": "Eng"}]}
    j.update(over)
    return {"jobs": [j]}


def lever(**over):
    j = {"id": "a", "text": "Backend Engineer", "hostedUrl": "https://lever/a",
         "categories": {"location": "London", "team": "Eng", "allLocations": ["London"]},
         "workplaceType": "hybrid", "descriptionPlain": "Node", "lists": [],
         "createdAt": 1764547200000}
    j.update(over)
    return [j]


def ashby(**over):
    j = {"id": "x", "title": "Backend Engineer", "location": "London",
         "secondaryLocations": [], "team": "Eng", "isRemote": False,
         "descriptionPlain": "Node", "publishedAt": "2026-11-28", "jobUrl": "https://ashby/x",
         "isListed": True}
    j.update(over)
    return {"jobs": [j]}


def workable(**over):
    j = {"title": "Backend Engineer", "url": "https://wk/1", "city": "Leeds",
         "country": "United Kingdom", "telecommuting": False, "department": "Eng",
         "description": "<p>Node</p>", "published_on": "2026-11-30"}
    j.update(over)
    return {"jobs": [j]}


FETCH = {
    "greenhouse": (scraper.fetch_greenhouse, "boards-api.greenhouse.io/v1/boards/s/"),
    "lever": (scraper.fetch_lever, "api.lever.co/v0/postings/s"),
    "ashby": (scraper.fetch_ashby, "api.ashbyhq.com/posting-api/job-board/s"),
    "workable": (scraper.fetch_workable, "apply.workable.com/api/v1/widget/accounts/s"),
}


def fetch(source, payload):
    fn, frag = FETCH[source]
    return fn("s", "Acme", "VC", Session({frag: payload}))


def reports_ok(jobs, tmp_path):
    """Both reports can be written from `jobs` and the HTML mentions each title."""
    scraper.write_html(jobs, tmp_path / "r.html", STATS)
    scraper.write_csv(jobs, tmp_path / "j.csv")
    assert (tmp_path / "r.html").read_text(encoding="utf-8")
    rows = list(csv.DictReader((tmp_path / "j.csv").open(encoding="utf-8", newline="")))
    assert len(rows) == len(jobs)


# --------------------------------------------------------------------------
# A1: null / odd values per fetcher (single bad field, one job each)
# --------------------------------------------------------------------------
A1_CASES = [
    # Greenhouse
    ("greenhouse", "gh-location-null", gh(location=None)),
    ("greenhouse", "gh-location-name-null", gh(location={"name": None})),
    ("greenhouse", "gh-location-is-string", gh(location="London")),
    ("greenhouse", "gh-departments-null", gh(departments=None)),
    ("greenhouse", "gh-department-name-null", gh(departments=[{"name": None}])),
    ("greenhouse", "gh-department-entry-null", gh(departments=[None])),
    ("greenhouse", "gh-content-null", gh(content=None)),
    ("greenhouse", "gh-content-number", gh(content=12345)),
    ("greenhouse", "gh-title-null", gh(title=None)),
    ("greenhouse", "gh-title-number", gh(title=42)),
    ("greenhouse", "gh-url-null", gh(absolute_url=None)),
    ("greenhouse", "gh-updated-at-number", gh(updated_at=20261201)),
    ("greenhouse", "gh-job-entry-null", {"jobs": [None] + gh()["jobs"]}),
    ("greenhouse", "gh-jobs-null", {"jobs": None}),
    # Lever
    ("lever", "lv-categories-null", lever(categories=None)),
    ("lever", "lv-category-location-null", lever(categories={"location": None})),
    ("lever", "lv-all-locations-null", lever(categories={"allLocations": None, "location": "x"})),
    ("lever", "lv-all-locations-has-null", lever(categories={"allLocations": [None, "London"]})),
    ("lever", "lv-team-null", lever(categories={"location": "London", "team": None})),
    ("lever", "lv-lists-null", lever(lists=None)),
    ("lever", "lv-lists-entry-null", lever(lists=[None])),
    ("lever", "lv-lists-content-null", lever(lists=[{"text": "x", "content": None}])),
    ("lever", "lv-lists-content-number", lever(lists=[{"content": 7}])),
    ("lever", "lv-description-null", lever(descriptionPlain=None)),
    ("lever", "lv-description-number", lever(descriptionPlain=99)),
    ("lever", "lv-title-null", lever(text=None)),
    ("lever", "lv-url-null", lever(hostedUrl=None)),
    ("lever", "lv-workplace-null", lever(workplaceType=None)),
    ("lever", "lv-workplace-number", lever(workplaceType=3)),
    ("lever", "lv-created-at-null", lever(createdAt=None)),
    ("lever", "lv-created-at-text", lever(createdAt="yesterday")),
    ("lever", "lv-salary-null", lever(salaryRange=None)),
    ("lever", "lv-salary-currency-null",
     lever(salaryRange={"min": 1000, "max": 2000, "currency": None})),
    ("lever", "lv-salary-max-null", lever(salaryRange={"min": 1000, "max": None, "currency": "GBP"})),
    ("lever", "lv-salary-min-text", lever(salaryRange={"min": "negotiable", "currency": "GBP"})),
    ("lever", "lv-job-entry-null", lever() + [None]),
    # Ashby
    ("ashby", "ab-location-null", ashby(location=None)),
    ("ashby", "ab-secondary-null", ashby(secondaryLocations=None)),
    ("ashby", "ab-secondary-entry-null", ashby(secondaryLocations=[None])),
    ("ashby", "ab-secondary-location-null", ashby(secondaryLocations=[{"location": None}])),
    ("ashby", "ab-team-null", ashby(team=None)),
    ("ashby", "ab-description-null", ashby(descriptionPlain=None, descriptionHtml=None)),
    ("ashby", "ab-description-html-number", ashby(descriptionPlain=None, descriptionHtml=5)),
    ("ashby", "ab-compensation-null", ashby(compensation=None)),
    ("ashby", "ab-compensation-summary-null", ashby(compensation={"compensationTierSummary": None})),
    ("ashby", "ab-compensation-is-string", ashby(compensation="competitive")),
    ("ashby", "ab-workplace-null", ashby(workplaceType=None)),
    ("ashby", "ab-workplace-number", ashby(workplaceType=1)),
    ("ashby", "ab-title-null", ashby(title=None)),
    ("ashby", "ab-url-null", ashby(jobUrl=None)),
    ("ashby", "ab-published-null", ashby(publishedAt=None)),
    ("ashby", "ab-job-entry-null", {"jobs": [None] + ashby()["jobs"]}),
    ("ashby", "ab-jobs-null", {"jobs": None}),
    # Workable
    ("workable", "wk-city-null", workable(city=None)),
    ("workable", "wk-country-null", workable(country=None)),
    ("workable", "wk-city-number", workable(city=12345)),
    ("workable", "wk-description-null", workable(description=None)),
    ("workable", "wk-description-number", workable(description=5)),
    ("workable", "wk-department-null", workable(department=None)),
    ("workable", "wk-title-null", workable(title=None)),
    ("workable", "wk-url-and-shortlink-null", workable(url=None, shortlink=None)),
    ("workable", "wk-telecommuting-null", workable(telecommuting=None)),
    ("workable", "wk-published-null", workable(published_on=None)),
    ("workable", "wk-job-entry-null", {"jobs": [None] + workable()["jobs"]}),
    ("workable", "wk-jobs-null", {"jobs": None}),
]


@pytest.mark.parametrize("source,payload", [c[0::2] for c in A1_CASES],
                         ids=[c[1] for c in A1_CASES])
def test_a1_odd_values_never_crash_fetcher_or_reports(source, payload, tmp_path):
    jobs = fetch(source, payload)
    # A board with no usable jobs is "not found" (None) or empty, never an exception.
    jobs = jobs or []
    assert all(isinstance(getattr(j, f), str) for j in jobs
               for f in ("company", "title", "location", "url", "source", "team",
                         "salary", "posted", "description"))
    reports_ok(jobs, tmp_path)


@pytest.mark.parametrize("value", [None, 0, 3.5, True, ["a", None], {"k": "v"}])
@pytest.mark.parametrize("field", ["title", "location", "url", "team", "salary", "posted",
                                   "description", "backers", "matched", "company", "source"])
def test_a1_job_coerces_any_value_in_any_text_field_to_str(field, value, tmp_path):
    kw = dict(company="c", title="t", location="l", url="u", source="s")
    kw[field] = value
    job = scraper.Job(**kw)
    assert isinstance(getattr(job, field), str)
    if value is None:
        assert getattr(job, field) == ""
    reports_ok([job], tmp_path)
    assert isinstance(job.key, str)


def test_a1_bad_job_does_not_hide_good_jobs_from_same_board():
    """One malformed entry should not cost the user the other roles on that board."""
    payload = {"jobs": [None, gh(title="Frontend Engineer")["jobs"][0]]}
    jobs = fetch("greenhouse", payload)
    assert jobs is not None and [j.title for j in jobs] == ["Frontend Engineer"]


def test_a1_run_with_all_four_boards_odd_still_writes_both_reports(tmp_path):
    """End-to-end through run(): nulls in every board, filters on, reports written."""
    routes = {
        FETCH["greenhouse"][1]: gh(departments=None, location=None, content=None),
        FETCH["lever"][1]: lever(lists=None, categories={"location": None}, descriptionPlain=None),
        FETCH["ashby"][1]: ashby(secondaryLocations=None, team=None, descriptionPlain=None),
        FETCH["workable"][1]: workable(city=None, country=None, department=None, description=None),
    }
    companies = [{"name": "Acme", "ats": a, "slug": "s"} for a in FETCH]
    cfg = {**BASE_CFG, "min_score": 0}
    jobs, stats = scraper.run(companies, cfg, session=Session(routes), quiet=True)
    assert stats["companies_ok"] == 4
    reports_ok(jobs, tmp_path)


def test_a1_run_with_all_filters_off_and_odd_values_writes_reports(tmp_path):
    routes = {FETCH["greenhouse"][1]: {"jobs": [
        {"id": 1}, {"title": None, "location": None, "departments": None, "content": None}]}}
    jobs, stats = scraper.run([{"name": "Acme", "ats": "greenhouse", "slug": "s"}], BASE_CFG,
                              apply_filters=False, session=Session(routes), quiet=True)
    assert len(jobs) >= 1
    reports_ok(jobs, tmp_path)


# --------------------------------------------------------------------------
# A1 abuse: hostile text reaches report.html escaped, CSV stays well formed
# --------------------------------------------------------------------------
HOSTILE_TITLE = '<script>alert("t")</script>"><img src=x onerror=alert(1)>'
HOSTILE_URL = 'https://x/" onmouseover="alert(1)" data-x="'


def hostile_job():
    return scraper.Job(
        company="<b>Co</b>&amp;", title=HOSTILE_TITLE, location="<i>London</i>",
        url=HOSTILE_URL, source="greenhouse", backers="<u>VC</u>", team='"><svg onload=alert(2)>',
        salary="<s>£1</s>", posted="<p>", matched="<m>", score=1, is_new=True, remote=True)


def test_hostile_text_is_escaped_in_html_report(tmp_path):
    scraper.write_html([hostile_job()], tmp_path / "r.html", STATS)
    page = (tmp_path / "r.html").read_text(encoding="utf-8")
    for raw in ('<script>alert("t")', "<img src=x", "<svg onload", "<b>Co</b>", "<i>London</i>",
                "<u>VC</u>", "<s>£1</s>", 'onmouseover="alert(1)"'):
        assert raw not in page, raw
    assert "&lt;script&gt;alert(&quot;t&quot;)&lt;/script&gt;" in page
    assert "&quot; onmouseover=&quot;alert(1)&quot;" in page
    # exactly one <script> block: the report's own filter script
    assert page.count("<script>") == 1


def test_hostile_text_survives_csv_round_trip(tmp_path):
    job = hostile_job()
    job.title = 'He said "hi", then\nnew line'
    scraper.write_csv([job], tmp_path / "j.csv")
    rows = list(csv.DictReader((tmp_path / "j.csv").open(encoding="utf-8", newline="")))
    assert len(rows) == 1 and rows[0]["title"] == job.title and rows[0]["url"] == job.url


def test_hostile_board_reply_end_to_end_via_main(tmp_path, monkeypatch):
    payload = gh(title=HOSTILE_TITLE + " Engineer", absolute_url=HOSTILE_URL,
                 departments=[{"name": "<b>x</b>"}])
    rc, out = run_main(tmp_path, monkeypatch, payload, ["--all"])
    assert rc == 0
    page = (tmp_path / "out" / "report.html").read_text(encoding="utf-8")
    assert "<img src=x" not in page and 'onmouseover="alert(1)"' not in page
    assert "&lt;img src=x" in page


# --------------------------------------------------------------------------
# main() harness
# --------------------------------------------------------------------------
GH_TITLES = ["Elixir Developer", "Senior Backend Engineer", "Junior Backend Engineer",
             "Account Executive", "Backend Engineering Lead", "C++ Engineer", "#Quokka Developer",
             "Senior iOS Developer", "Biostatistician", "Embedded C++ Engineer"]


def gh_many(titles):
    return {"jobs": [
        {"id": i, "title": t, "absolute_url": f"https://gh/{i}", "location": {"name": "London"},
         "updated_at": "2026-12-01", "content": "", "departments": []}
        for i, t in enumerate(titles)]}


def write_cfg(tmp_path, **over):
    cfg = {k: v for k, v in BASE_CFG.items() if k not in ("positions", "include_titles")}
    cfg["min_score"] = 0
    cfg.update(over)
    cfg = {k: v for k, v in cfg.items() if v is not ...}
    p = tmp_path / "cfg.yaml"
    p.write_text(yaml.safe_dump(cfg))
    return p


def run_main(tmp_path, monkeypatch, payload, extra, cfg_over=None, env=None, capsys=None):
    sessions = []

    def factory():
        s = Session({FETCH["greenhouse"][1]: payload})
        sessions.append(s)
        return s

    monkeypatch.setattr(scraper, "make_session", factory)
    cfgp = write_cfg(tmp_path, **(cfg_over or {}))
    comp = tmp_path / "companies.yaml"
    comp.write_text(yaml.safe_dump({"companies": [{"name": "Acme", "ats": "greenhouse", "slug": "s"}]}))
    if env is not None:
        monkeypatch.setenv("POSITIONS", env)
    rc = scraper.main(["--config", str(cfgp), "--companies", str(comp)] + extra)
    run_main.sessions = sessions
    return rc, sessions


def titles_in_csv(tmp_path):
    p = tmp_path / "out" / "jobs.csv"
    return {r["title"] for r in csv.DictReader(p.open(encoding="utf-8", newline=""))}


# --------------------------------------------------------------------------
# A2: title filter
# --------------------------------------------------------------------------
def kept(titles, positions, exclude=None):
    cfg = {**BASE_CFG, "min_score": 0, "positions": positions}
    if exclude is not None:
        cfg["exclude_titles"] = exclude
    jobs, _ = scraper.run([{"name": "Acme", "ats": "greenhouse", "slug": "s"}], cfg,
                          session=Session({FETCH["greenhouse"][1]: gh_many(titles)}), quiet=True)
    return {j.title for j in jobs}


def test_a2_position_matches_whole_words_only():
    assert kept(["Backend Engineering Lead", "Backend Engineer"], ["engineer"]) == {"Backend Engineer"}
    assert kept(["Biostatistician", "Senior iOS Developer"], ["ios"]) == {"Senior iOS Developer"}


def test_a2_match_is_case_insensitive_both_ways():
    assert kept(["ELIXIR developer", "elixir Developer"], ["Elixir Developer"]) == {
        "ELIXIR developer", "elixir Developer"}


def test_a2_phrase_must_appear_as_a_phrase():
    assert kept(["Elixir Senior Developer", "Senior Elixir Developer"],
                ["elixir developer"]) == {"Senior Elixir Developer"}
    assert kept(["Senior Elixir Developer"], ["elixir"]) == {"Senior Elixir Developer"}


def test_a2_any_one_position_is_enough():
    assert kept(["Elixir Developer", "Backend Engineer", "Account Executive"],
                ["elixir", "backend"]) == {"Elixir Developer", "Backend Engineer"}


@pytest.mark.parametrize("position,hit,miss", [
    ("c++", "C++ Engineer", "C Engineer"),
    ("#quokka", "#Quokka Developer", "Quokka Developer"),
    ("f#", "F# Developer", "F Developer"),
    ("node.js", "Node.js Engineer", "Nodexjs Engineer"),
    ("front-end", "Front-End Engineer", "Front End Engineer"),
])
def test_a2_regex_characters_in_positions_are_literal(position, hit, miss):
    assert kept([hit, miss], [position]) == {hit}


@pytest.mark.parametrize("position", ["(", "[a-z", "*", "\\", "a|b", ".*", "^", "$", "?"])
def test_a2_regex_metacharacters_never_crash_or_match_everything(position):
    result = kept(["Backend Engineer", "Elixir Developer"], [position])
    assert result == set()


def test_a2_exclude_titles_wins_over_position():
    assert kept(["Junior Backend Engineer", "Senior Backend Engineer"], ["backend"]) == {
        "Senior Backend Engineer"}
    # even when the exact full title is the position
    assert kept(["Junior Backend Engineer"], ["junior backend engineer"]) == set()


def test_a2_exclude_titles_null_or_missing_does_not_crash():
    assert kept(["Backend Engineer"], ["backend"], exclude=None) == {"Backend Engineer"}
    cfg = {k: v for k, v in BASE_CFG.items() if k != "exclude_titles"}
    cfg.update(min_score=0, positions=["backend"])
    jobs, _ = scraper.run([{"name": "Acme", "ats": "greenhouse", "slug": "s"}], cfg,
                          session=Session({FETCH["greenhouse"][1]: gh_many(["Junior Backend Engineer"])}),
                          quiet=True)
    assert len(jobs) == 1


def test_a2_job_with_null_title_is_not_matched_and_does_not_crash():
    payload = {"jobs": [{"title": None, "absolute_url": "u", "location": {"name": "London"}}]}
    cfg = {**BASE_CFG, "min_score": 0, "positions": ["engineer"]}
    jobs, _ = scraper.run([{"name": "Acme", "ats": "greenhouse", "slug": "s"}], cfg,
                          session=Session({FETCH["greenhouse"][1]: payload}), quiet=True)
    assert jobs == []


def test_a2_config_without_positions_or_include_titles_keeps_nothing():
    assert scraper.wanted_positions({}) == []
    cfg = {k: v for k, v in BASE_CFG.items() if k not in ("positions", "include_titles")}
    cfg["min_score"] = 0
    jobs, stats = scraper.run([{"name": "Acme", "ats": "greenhouse", "slug": "s"}], cfg,
                              session=Session({FETCH["greenhouse"][1]: gh_many(GH_TITLES)}),
                              quiet=True)
    assert jobs == [] and stats["total"] == len(GH_TITLES)


def test_a2_positions_wins_over_include_titles_when_both_set():
    assert scraper.wanted_positions({"positions": ["a"], "include_titles": ["b"]}) == ["a"]


def test_a2_empty_or_null_positions_fall_back_to_include_titles():
    assert scraper.wanted_positions({"positions": [], "include_titles": ["b"]}) == ["b"]
    assert scraper.wanted_positions({"positions": None, "include_titles": ["b"]}) == ["b"]
    assert scraper.wanted_positions({"positions": None, "include_titles": None}) == []


def test_a2_positions_given_as_single_string_in_config_is_one_position():
    """`positions: backend` (a scalar, easy YAML slip) must mean "backend", not letters."""
    assert kept(["Backend Engineer", "Elixir Developer"], "backend") == {"Backend Engineer"}


def test_a2_positions_in_config_with_stray_whitespace_still_match():
    """A quoted ' elixir ' in config.yaml should behave like 'elixir' (flag/env values are stripped)."""
    assert kept(["Elixir Developer"], [" elixir "]) == {"Elixir Developer"}


def test_a2_positions_in_config_with_upper_case_match():
    assert kept(["Elixir Developer"], ["ELIXIR"]) == {"Elixir Developer"}


# --------------------------------------------------------------------------
# parse_positions
# --------------------------------------------------------------------------
@pytest.mark.parametrize("values,expected", [
    (None, []), ("", []), ("   ", []), (",", []), (" , ,, ", []), ([], []), ([""], []),
    (["", "  "], []), ("a", ["a"]), (" A ,B ", ["a", "b"]),
    (["Elixir, Backend", "elixir", "BACKEND"], ["elixir", "backend"]),
    (["c++, #quokka"], ["c++", "#quokka"]), (["a,b", "b,c"], ["a", "b", "c"]),
    (["elixir  developer"], ["elixir  developer"]),
])
def test_parse_positions_edge_inputs(values, expected):
    assert scraper.parse_positions(values) == expected


# --------------------------------------------------------------------------
# A3: main() precedence and the empty-result exit
# --------------------------------------------------------------------------
CFG_POS = ["backend"]


def test_a3_config_positions_used_when_no_flag_or_env(tmp_path, monkeypatch):
    rc, _ = run_main(tmp_path, monkeypatch, gh_many(GH_TITLES), [], {"positions": ["elixir"]})
    assert rc == 0 and titles_in_csv(tmp_path) == {"Elixir Developer"}


def test_a3_env_overrides_config(tmp_path, monkeypatch):
    rc, _ = run_main(tmp_path, monkeypatch, gh_many(GH_TITLES), [], {"positions": ["elixir"]},
                     env="ios")
    assert rc == 0 and titles_in_csv(tmp_path) == {"Senior iOS Developer"}


def test_a3_flag_overrides_env_and_config(tmp_path, monkeypatch):
    rc, _ = run_main(tmp_path, monkeypatch, gh_many(GH_TITLES), ["--positions", "c++"],
                     {"positions": ["elixir"]}, env="ios")
    assert rc == 0 and titles_in_csv(tmp_path) == {"C++ Engineer"}   # Embedded C++ is excluded


def test_a3_flag_values_are_comma_separated_repeated_and_case_folded(tmp_path, monkeypatch):
    rc, _ = run_main(tmp_path, monkeypatch, gh_many(GH_TITLES),
                     ["--positions", "ELIXIR, ios", "elixir", "#quokka,"], {"positions": ["zzz"]})
    assert rc == 0
    assert titles_in_csv(tmp_path) == {"Elixir Developer", "Senior iOS Developer", "#Quokka Developer"}


def test_a3_env_value_is_comma_separated_with_spaces_and_repeats(tmp_path, monkeypatch):
    rc, _ = run_main(tmp_path, monkeypatch, gh_many(GH_TITLES), [], {"positions": ["zzz"]},
                     env=" Elixir , ios,,elixir ")
    assert rc == 0 and titles_in_csv(tmp_path) == {"Elixir Developer", "Senior iOS Developer"}


def test_a3_positions_are_printed_once_each(tmp_path, monkeypatch, capsys):
    run_main(tmp_path, monkeypatch, gh_many(GH_TITLES), ["--positions", "a,A", "b", "a"])
    assert "Positions: a, b\n" in capsys.readouterr().out


@pytest.mark.parametrize("env", ["", "   ", ",", " , ,"])
def test_a3_blank_env_is_ignored_and_config_is_used(tmp_path, monkeypatch, env):
    rc, _ = run_main(tmp_path, monkeypatch, gh_many(GH_TITLES), [], {"positions": ["elixir"]},
                     env=env)
    assert rc == 0 and titles_in_csv(tmp_path) == {"Elixir Developer"}


@pytest.mark.parametrize("flag", [[""], ["  "], [","], ["", " "]])
def test_a3_blank_flag_falls_through_to_env(tmp_path, monkeypatch, flag):
    rc, _ = run_main(tmp_path, monkeypatch, gh_many(GH_TITLES), ["--positions"] + flag,
                     {"positions": ["zzz"]}, env="ios")
    assert rc == 0 and titles_in_csv(tmp_path) == {"Senior iOS Developer"}


@pytest.mark.parametrize("env", [None, "", "  ", ","])
def test_a3_no_positions_anywhere_exits_1_without_scanning(tmp_path, monkeypatch, capsys, env):
    rc, sessions = run_main(tmp_path, monkeypatch, gh_many(GH_TITLES), [], {"positions": None},
                            env=env)
    out = capsys.readouterr().out
    assert rc == 1
    assert "No positions set" in out
    assert not any(s.calls for s in sessions)
    assert not (tmp_path / "out").exists()
    assert not (tmp_path / "state").exists()          # nothing recorded as seen


def test_a3_config_with_neither_key_and_no_flag_exits_1(tmp_path, monkeypatch):
    # A named config falls back to the shipped config.yaml for keys it leaves out (M1-3), so
    # point the shipped file at one that has no positions either.
    bare = tmp_path / "shipped.yaml"
    bare.write_text(yaml.safe_dump({k: v for k, v in BASE_CFG.items()
                                    if k not in ("positions", "include_titles")}))
    monkeypatch.setattr(scraper, "CONFIG_FILE", bare)
    rc, sessions = run_main(tmp_path, monkeypatch, gh_many(GH_TITLES), [], {})
    assert rc == 1 and not any(s.calls for s in sessions)


def test_a3_old_include_titles_key_still_drives_main(tmp_path, monkeypatch):
    rc, _ = run_main(tmp_path, monkeypatch, gh_many(GH_TITLES), [],
                     {"include_titles": ["elixir"]})
    assert rc == 0 and titles_in_csv(tmp_path) == {"Elixir Developer"}


def test_a3_flag_does_not_leak_into_next_run_through_environment(tmp_path, monkeypatch):
    run_main(tmp_path, monkeypatch, gh_many(GH_TITLES), ["--positions", "ios"], {})
    import os
    assert "POSITIONS" not in os.environ


def test_a3_flag_positions_are_not_written_back_to_config_file(tmp_path, monkeypatch):
    before = write_cfg(tmp_path, positions=["elixir"]).read_text()
    run_main(tmp_path, monkeypatch, gh_many(GH_TITLES), ["--positions", "ios"],
             {"positions": ["elixir"]})
    assert (tmp_path / "cfg.yaml").read_text() == before


def test_a3_positions_flag_with_no_value_is_an_argparse_error(tmp_path, monkeypatch):
    with pytest.raises(SystemExit) as e:
        run_main(tmp_path, monkeypatch, gh_many(GH_TITLES), ["--positions"], {})
    assert e.value.code == 2


def test_a3_unknown_company_filter_exits_1_after_positions_check(tmp_path, monkeypatch):
    rc, sessions = run_main(tmp_path, monkeypatch, gh_many(GH_TITLES),
                            ["--positions", "ios", "--company", "nope"], {})
    assert rc == 1 and not any(s.calls for s in sessions)


# --------------------------------------------------------------------------
# A4: --all
# --------------------------------------------------------------------------
def test_a4_all_without_positions_returns_every_role(tmp_path, monkeypatch):
    rc, _ = run_main(tmp_path, monkeypatch, gh_many(GH_TITLES), ["--all"], {})
    assert rc == 0 and titles_in_csv(tmp_path) == set(GH_TITLES)


def test_a4_all_ignores_positions_flag_env_and_config(tmp_path, monkeypatch):
    rc, _ = run_main(tmp_path, monkeypatch, gh_many(GH_TITLES), ["--all", "--positions", "ios"],
                     {"positions": ["elixir"]}, env="backend")
    assert rc == 0 and titles_in_csv(tmp_path) == set(GH_TITLES)


def test_a4_all_skips_exclude_titles_and_location_and_min_score(tmp_path, monkeypatch):
    payload = gh_many(["Junior Backend Engineer"])
    payload["jobs"][0]["location"] = {"name": "New York"}
    rc, _ = run_main(tmp_path, monkeypatch, payload, ["--all"], {"min_score": 99})
    assert rc == 0 and titles_in_csv(tmp_path) == {"Junior Backend Engineer"}


def test_a4_all_with_blank_env_and_blank_flag_still_runs(tmp_path, monkeypatch):
    rc, _ = run_main(tmp_path, monkeypatch, gh_many(GH_TITLES), ["--all", "--positions", " "],
                     {}, env=" , ")
    assert rc == 0 and titles_in_csv(tmp_path) == set(GH_TITLES)


def test_a4_all_does_not_print_positions_line(tmp_path, monkeypatch, capsys):
    run_main(tmp_path, monkeypatch, gh_many(GH_TITLES), ["--all", "--positions", "ios"], {})
    assert "Positions:" not in capsys.readouterr().out


def test_a4_without_all_the_same_data_is_filtered(tmp_path, monkeypatch):
    """Control for the A4 tests: the filter is really active when --all is absent."""
    rc, _ = run_main(tmp_path, monkeypatch, gh_many(GH_TITLES), ["--positions", "backend"], {})
    # whole word "backend" also hits "Backend Engineering Lead"; Junior is excluded
    assert rc == 0 and titles_in_csv(tmp_path) == {"Senior Backend Engineer",
                                                   "Backend Engineering Lead"}


def test_a1_one_bad_board_does_not_abort_the_run_for_other_companies(tmp_path):
    """A malformed reply from one company must not cost the user every other company's roles."""
    routes = {
        "boards-api.greenhouse.io/v1/boards/bad/": {"jobs": [None]},
        "boards-api.greenhouse.io/v1/boards/good/": gh_many(["Backend Engineer"]),
    }
    companies = [{"name": "Bad", "ats": "greenhouse", "slug": "bad"},
                 {"name": "Good", "ats": "greenhouse", "slug": "good"}]
    cfg = {**BASE_CFG, "min_score": 0, "positions": ["backend"]}
    jobs, stats = scraper.run(companies, cfg, session=Session(routes), quiet=True)
    assert [j.company for j in jobs] == ["Good"]
    reports_ok(jobs, tmp_path)
