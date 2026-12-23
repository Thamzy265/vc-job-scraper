"""Offline tests: fake API responses in the shape each job system returns."""
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import scraper  # noqa: E402

CFG = yaml.safe_load((Path(scraper.ROOT) / "config.yaml").read_text())

GREENHOUSE = {"jobs": [
    {"id": 1, "title": "Senior Full Stack Engineer", "absolute_url": "https://gh/1",
     "location": {"name": "Bristol, UK"}, "updated_at": "2026-12-01T10:00:00Z",
     "content": "&lt;p&gt;Svelte, Node.js, TypeScript and Docker. £70,000 - £90,000&lt;/p&gt;",
     "departments": [{"name": "Engineering"}]},
    {"id": 2, "title": "Account Executive", "absolute_url": "https://gh/2",
     "location": {"name": "London"}, "updated_at": "2026-12-01", "content": "", "departments": []},
    {"id": 3, "title": "Backend Engineer", "absolute_url": "https://gh/3",
     "location": {"name": "Remote - US"}, "updated_at": "2026-12-01", "content": "Node", "departments": []},
]}
LEVER = [
    {"id": "a", "text": "Platform Engineer", "hostedUrl": "https://lever/a",
     "categories": {"location": "Remote", "team": "Platform", "allLocations": ["Remote"]},
     "workplaceType": "remote", "descriptionPlain": "Python and Docker", "lists": [],
     "createdAt": 1764547200000,
     "salaryRange": {"min": 65000, "max": 85000, "currency": "GBP", "interval": "per-year-salary"}},
    {"id": "b", "text": "Junior Frontend Developer", "hostedUrl": "https://lever/b",
     "categories": {"location": "London"}, "descriptionPlain": "Svelte", "lists": [], "createdAt": 0},
]
ASHBY = {"jobs": [
    {"id": "x", "title": "Software Engineer, Product", "location": "London",
     "secondaryLocations": [{"location": "Remote (UK)"}], "team": "Engineering",
     "isRemote": True, "descriptionPlain": "TypeScript, Postgres, Node", "publishedAt": "2026-11-28T00:00:00Z",
     "jobUrl": "https://ashby/x", "isListed": True,
     "compensation": {"compensationTierSummary": "£80K – £110K • Offers Equity"}},
    {"id": "y", "title": "Machine Learning Engineer", "location": "London", "isRemote": False,
     "descriptionPlain": "", "jobUrl": "https://ashby/y", "isListed": True},
]}
WORKABLE = {"name": "Acme", "jobs": [
    {"title": "Senior Django Developer", "shortcode": "Q1", "url": "https://wk/q1",
     "city": "Leeds", "country": "United Kingdom", "telecommuting": False, "department": None,
     "description": "<p>Ruby, Django, MySQL, Svelte</p>", "published_on": "2026-11-30"},
]}


class FakeResp:
    def __init__(self, status, payload=None):
        self.status_code, self._p = status, payload

    def json(self):
        return self._p


class FakeSession:
    """Routes URLs to fixtures; everything else is a 404."""
    ROUTES = {
        "boards-api.greenhouse.io/v1/boards/acmegh/": GREENHOUSE,
        "api.eu.lever.co/v0/postings/acmelever": LEVER,
        "api.ashbyhq.com/posting-api/job-board/acme-ashby": ASHBY,
        "apply.workable.com/api/v1/widget/accounts/acmewk": WORKABLE,
    }

    def __init__(self):
        self.calls = []

    def get(self, url, **kw):
        self.calls.append(url)
        for frag, payload in self.ROUTES.items():
            if frag in url:
                return FakeResp(200, payload)
        return FakeResp(404)


@pytest.fixture(autouse=True)
def tmp_state(tmp_path, monkeypatch):
    monkeypatch.setattr(scraper, "STATE_FILE", tmp_path / "seen.json")
    monkeypatch.setattr(scraper, "DISCOVERY_CACHE", tmp_path / "cache.json")


COMPANIES = [
    {"name": "AcmeGH"},                        # discovered on greenhouse
    {"name": "Acme Lever", "slugs": ["acmelever"]},  # discovered on EU lever host
    {"name": "Acme Ashby"},                    # discovered via hyphen slug
    {"name": "Acme WK", "ats": "workable", "slug": "acmewk", "backers": ["Seedcamp"]},
    {"name": "Ghost Co"},                      # not found anywhere
]


def test_end_to_end_filters_and_scores():
    jobs, stats = scraper.run(COMPANIES, CFG, session=FakeSession(), quiet=True)
    titles = {j.title for j in jobs}
    assert titles == {"Senior Full Stack Engineer", "Platform Engineer",
                      "Software Engineer, Product", "Senior Django Developer"}
    # filtered out: sales title, US-only remote, junior, ML
    assert stats["total"] == 8 and stats["companies_ok"] == 4
    assert [n for n, _ in stats["problems"]] == ["Ghost Co"]
    assert all(j.is_new for j in jobs)
    top = jobs[0]
    assert top.title == "Senior Full Stack Engineer"      # stack + senior + title bonus
    assert top.salary.startswith("£70,000")
    assert "typescript" in top.matched


def test_salary_and_fields_per_source():
    jobs, _ = scraper.run(COMPANIES, CFG, session=FakeSession(), quiet=True)
    by = {j.source: j for j in jobs}
    assert by["lever"].salary == "£65,000–£85,000" and by["lever"].remote
    assert by["ashby"].salary.startswith("£80K") and "Remote (UK)" in by["ashby"].location
    assert by["workable"].backers == "Seedcamp" and by["workable"].location == "Leeds, United Kingdom"


def test_second_run_marks_nothing_new_and_uses_cache():
    _, first = scraper.run(COMPANIES, CFG, session=FakeSession(), quiet=True)
    scraper.save_seen(first["seen"])   # run() never saves; main() does, after the reports
    s2 = FakeSession()
    jobs, stats = scraper.run(COMPANIES, CFG, session=s2, quiet=True)
    assert stats["new"] == 0 and not any(j.is_new for j in jobs)
    # cached companies are hit directly: one call each for GH/Ashby/Workable, two for Lever (US then EU host)
    known = [u for u in s2.calls if "acme" in u]
    assert len(known) == 5


def test_location_rules():
    J = lambda loc, remote=False: scraper.Job("c", "Engineer", loc, "u", "x", remote=remote)
    assert scraper.location_ok(J("London, UK"), CFG)
    assert scraper.location_ok(J("New York / London"), CFG)       # UK also listed
    assert not scraper.location_ok(J("Remote - US", True), CFG)
    assert scraper.location_ok(J("Remote", True), CFG)
    assert not scraper.location_ok(J("Berlin"), CFG)
    assert not scraper.word_hit("us", "austin, tx")


def test_null_fields_do_not_break_the_report(tmp_path):
    job = scraper.Job("Acme", "Engineer", None, "https://x", "workable", team=None, salary=None)
    assert job.team == "" and job.location == "" and job.salary == ""
    scraper.write_html([job], tmp_path / "r.html",
                       {"date": "2026-12-06", "matched": 1, "new": 0, "companies_ok": 1, "total": 1})
    scraper.write_csv([job], tmp_path / "j.csv")


def test_positions_list_decides_which_titles_match():
    cfg = {**CFG, "positions": ["django developer", "platform engineer"]}
    cfg.pop("include_titles", None)
    jobs, _ = scraper.run(COMPANIES, cfg, session=FakeSession(), quiet=True)
    assert {j.title for j in jobs} == {"Senior Django Developer", "Platform Engineer"}
    # the old key name still works
    assert scraper.wanted_positions({"include_titles": ["engineer"]}) == ["engineer"]


def test_parse_positions_accepts_lists_and_comma_strings():
    assert scraper.parse_positions(["Elixir Developer", "backend, iOS"]) == [
        "elixir developer", "backend", "ios"]
    assert scraper.parse_positions("a, b,,a") == ["a", "b"]
    assert scraper.parse_positions(None) == []


def test_reports_written(tmp_path):
    jobs, stats = scraper.run(COMPANIES, CFG, session=FakeSession(), quiet=True)
    scraper.write_csv(jobs, tmp_path / "j.csv")
    scraper.write_html(jobs, tmp_path / "r.html", stats)
    html = (tmp_path / "r.html").read_text()
    assert "Senior Full Stack Engineer" in html and "NEW" in html
    assert (tmp_path / "j.csv").read_text().count("\n") == len(jobs) + 1
