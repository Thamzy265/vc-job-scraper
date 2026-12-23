"""M1-13 tester: the Lever and Workable fixtures in test_scraper.py use plain example words in their
descriptions, but no test there checks that a description (or a Lever list block) reaches the job, so a
parser that dropped them would still pass. These tests lock that, with made-up words only.
The Ashby tests (M1-13 review R8) lock the same for Ashby, including the fallback to the HTML description.
Shapes follow the fixtures in tests/test_scraper.py (Lever postings list, Workable widget account,
Ashby job board)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import scraper  # noqa: E402


class _Resp:
    status_code = 200

    def __init__(self, payload):
        self._p = payload

    def json(self):
        return self._p


class _Session:
    def __init__(self, payload):
        self._payload = payload

    def get(self, url, **kw):
        return _Resp(self._payload)


def _score(job, stack):
    cfg = {"stack": stack, "seniority_bonus": [], "title_bonus": [], "home_locations": [], "remote": False,
           "weights": {"stack_hit": 10, "seniority": 0, "title": 0, "home_location": 0, "remote": 0,
                       "has_salary": 0}}
    scraper.score(job, cfg)
    return job


def test_lever_description_and_list_blocks_reach_the_job_and_the_score():
    posting = {"id": "a", "text": "Quokka Developer", "hostedUrl": "https://lever/a",
               "categories": {"location": "London"}, "descriptionPlain": "We use Zebrafish daily",
               "lists": [{"text": "Needs", "content": "<li>Wombat skills</li>"}], "createdAt": 0}
    (job,) = scraper.fetch_lever("acme", "Acme", [], _Session([posting]))
    assert "zebrafish" in job.description.lower() and "wombat" in job.description.lower()
    _score(job, ["zebrafish", "wombat", "absentword"])
    assert job.matched == "zebrafish, wombat"


def test_workable_description_reaches_the_job_and_the_score():
    data = {"jobs": [{"title": "Quokka Developer", "url": "https://wk/1", "city": "Leeds", "country": "UK",
                      "telecommuting": False, "department": None,
                      "description": "<p>Zebrafish, <b>Wombat</b></p>", "published_on": "2026-11-30"}]}
    (job,) = scraper.fetch_workable("acme", "Acme", [], _Session(data))
    assert "zebrafish" in job.description.lower() and "wombat" in job.description.lower()
    _score(job, ["zebrafish", "wombat", "absentword"])
    assert job.matched == "zebrafish, wombat"


def _ashby_board(**description_fields):
    return {"jobs": [{"id": "x", "title": "Quokka Developer", "location": "London", "isListed": True,
                      "jobUrl": "https://ashby/x", "publishedAt": "2026-11-28T00:00:00Z",
                      **description_fields}]}


def test_ashby_description_reaches_the_job_and_the_score():
    data = _ashby_board(descriptionPlain="We use Zebrafish and Wombat",
                        descriptionHtml="<p>Only <b>Platypus</b> here</p>")
    (job,) = scraper.fetch_ashby("acme", "Acme", [], _Session(data))
    assert "zebrafish" in job.description.lower() and "wombat" in job.description.lower()
    assert "platypus" not in job.description.lower()      # the plain text wins when it is there
    _score(job, ["zebrafish", "wombat", "platypus"])
    assert job.matched == "zebrafish, wombat"


@pytest.mark.parametrize("plain", [{}, {"descriptionPlain": None}, {"descriptionPlain": ""}])
def test_ashby_falls_back_to_the_html_description_when_the_plain_one_is_missing(plain):
    data = _ashby_board(descriptionHtml="<p>Zebrafish, <b>Wombat</b></p>", **plain)
    (job,) = scraper.fetch_ashby("acme", "Acme", [], _Session(data))
    assert "zebrafish" in job.description.lower() and "wombat" in job.description.lower()
    assert "<" not in job.description                      # tags are stripped
    _score(job, ["zebrafish", "wombat", "absentword"])
    assert job.matched == "zebrafish, wombat"
