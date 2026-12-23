"""M1-14 re-check (tester), R6: an impossible date or salary number in one Lever advert leaves only
that field empty. The company, the other adverts and the advert's other fields stay.

Dates and salaries: huge, negative, NaN, infinity, strings, booleans, containers. Both the two helper
functions and a whole board read through the real JSON parser (Python's json accepts NaN, Infinity and
1e999, which is infinity), so the values arrive as a board would deliver them.
"""
import json
import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import scraper  # noqa: E402
from test_security_review import clean_env, stub_session, ok  # noqa: E402,F401

URL = "https://api.lever.co/v0/postings/acme?mode=json"
GOOD_MS = 1_700_000_000_000          # 2023-11-14
GOOD_DATE = "2023-11-14"


# ==========================================================================
# 1. The date
# ==========================================================================
IMPOSSIBLE_DATES = [
    1e20, -1e20, 1e308, -1e308, 1.7976931348623157e308, float("inf"), float("-inf"), float("nan"),
    10 ** 30, 10 ** 400, -(10 ** 400), 10 ** 4000, 253402300800000, 253402300800001, -62135596800001,
    -62135596800000 * 10, 2 ** 63, -(2 ** 63), 2 ** 64, 9_999_999_999_999_999,
    "1e20", "abc", "", " ", "NaN", "inf", "-inf", "1" * 5000, "9" * 400, "0x10",
    None, [], {}, [1], {"a": 1}, (), object(), b"abc", complex(1, 2),
]


@pytest.mark.parametrize("value", IMPOSSIBLE_DATES, ids=lambda v: repr(v)[:30])
def test_r6_an_impossible_date_is_an_empty_date_not_an_exception(value):
    assert scraper.iso_from_ms(value) == ""


@pytest.mark.parametrize("value,expected", [
    (GOOD_MS, GOOD_DATE), (float(GOOD_MS), GOOD_DATE), (str(GOOD_MS), GOOD_DATE), (str(GOOD_MS).encode(), GOOD_DATE),
    (0, "1970-01-01"), (999, "1970-01-01"), (1000, "1970-01-01"), (86_399_999, "1970-01-01"), (86_400_000, "1970-01-02"),
    (253402214400000, "9999-12-31"), (-86_400_000, "1969-12-31"), (-1, "1969-12-31"),
    (1.5, "1970-01-01"), (" 1700000000000 ", GOOD_DATE), ("+1700000000000", GOOD_DATE),
    ("١٢٣", "1970-01-01"), (b"123", "1970-01-01"),   # digits of another script, and bytes, are numbers too
])
def test_r6_ordinary_dates_are_still_read(value, expected):
    assert scraper.iso_from_ms(value) == expected


def test_r6_the_edges_of_the_calendar_do_not_raise_whatever_the_platform_says():
    for ms in (-62135596800000, -62135596800000 + 86_400_000, -62135596800001, 253402300799999, 253402300800000,
               -(2 ** 31) * 1000, 2 ** 31 * 1000, 2 ** 32 * 1000, -(2 ** 40) * 1000, 2 ** 40 * 1000, 2 ** 50 * 1000):
        out = scraper.iso_from_ms(ms)
        assert out == "" or len(out) == 10 and out[4] == "-" and out[7] == "-", (ms, out)


# ==========================================================================
# 2. The salary
# ==========================================================================
IMPOSSIBLE_SALARIES = [
    {"min": float("inf"), "max": 1}, {"min": float("-inf")}, {"min": float("nan")}, {"min": 1, "max": float("inf")},
    {"min": 1, "max": float("-inf")}, {"min": 1, "max": float("nan")}, {"min": 1e999}, {"min": 1e308 * 10},
    {"min": "abc"}, {"min": ""}, {"min": "1e3"}, {"min": "NaN"}, {"min": "inf"}, {"min": "1" * 5000},
    {"min": 100, "max": "abc"}, {"min": 100, "max": "1e3"}, {"min": 100, "max": [1]}, {"min": 100, "max": {"a": 1}},
    {"min": None}, {"min": []}, {"min": {}}, {"min": [1]}, {"max": 5}, {}, None, "", "50000", 50000, [], [1, 2],
    {"min": 0}, {"min": 0, "max": 100}, {"min": 0.0}, {"min": 0.4}, {"min": "0"},
]


@pytest.mark.parametrize("rng", IMPOSSIBLE_SALARIES, ids=lambda v: repr(v)[:40])
def test_r6_an_impossible_or_missing_salary_is_an_empty_salary_not_an_exception(rng):
    assert scraper.lever_salary(rng) == ""


@pytest.mark.parametrize("rng,expected", [
    ({"min": 50000, "max": 70000, "currency": "GBP"}, "£50,000–£70,000"),
    ({"min": 50000, "max": 70000, "currency": "USD"}, "USD 50,000–USD 70,000"),
    ({"min": 50000, "max": 70000}, "50,000–70,000"),
    ({"min": 50000}, "50,000–50,000"),
    ({"min": 50000, "max": 0, "currency": "GBP"}, "£50,000–£50,000"),
    ({"min": 50000, "max": None, "currency": "GBP"}, "£50,000–£50,000"),
    ({"min": "50000", "max": "70000", "currency": "GBP"}, "£50,000–£70,000"),
    ({"min": 50000.9, "max": 70000.9, "currency": "GBP"}, "£50,000–£70,000"),
    ({"min": 10 ** 30, "max": 10 ** 31}, f"{10 ** 30:,}–{10 ** 31:,}"),
    ({"min": 1e20, "max": 1e21}, f"{10 ** 20:,}–{10 ** 21:,}"),
    ({"min": 50000, "max": 70000, "currency": ""}, "50,000–70,000"),
    ({"min": 50000, "max": 70000, "currency": None}, "50,000–70,000"),
])
def test_r6_ordinary_salaries_are_still_written_as_before(rng, expected):
    assert scraper.lever_salary(rng) == expected


def test_r6_a_salary_of_the_largest_size_json_allows_does_not_raise():
    big = 10 ** 4299   # 4,300 digits: the most int() and format() will take
    assert scraper.lever_salary({"min": big, "max": big}).count("0") > 4000
    assert scraper.lever_salary({"min": "9" * 4300}).startswith("9,")


# ==========================================================================
# 3. A whole board: only the bad field of the bad advert is empty
# ==========================================================================
def posting(text, **over):
    j = {"text": text, "hostedUrl": f"https://jobs.lever.co/acme/{text.replace(' ', '-')}",
         "categories": {"location": "London", "team": "Eng"}, "workplaceType": "hybrid",
         "descriptionPlain": "Python and more", "createdAt": GOOD_MS,
         "salaryRange": {"min": 60000, "max": 80000, "currency": "GBP"}}
    j.update(over)
    return j


def board(postings):
    return fetch_through_json(json.dumps(postings).encode())


def fetch_through_json(body):
    """The board is parsed by the real json module, as requests does for a real reply."""
    session, _ = stub_session({URL: ok(body)})
    return scraper.fetch_lever("acme", "Acme", "Backer", session)


GOOD_SALARY = "£60,000–£80,000"


def test_r6_a_board_with_one_bad_date_keeps_every_advert_and_every_other_field():
    jobs = board([posting("First"), posting("Bad date", createdAt=1e20), posting("Third")])
    assert [j.title for j in jobs] == ["First", "Bad date", "Third"]
    assert [j.posted for j in jobs] == [GOOD_DATE, "", GOOD_DATE]
    bad = jobs[1]
    assert bad.salary == GOOD_SALARY and bad.location == "London" and bad.team == "Eng"
    assert bad.url.endswith("Bad-date") and bad.description.startswith("Python")


def test_r6_a_board_with_one_bad_salary_keeps_every_advert_and_every_other_field():
    jobs = board([posting("First"), posting("Bad salary", salaryRange={"min": 1, "max": 1e999, "currency": "GBP"}),
                  posting("Third")])
    assert [j.title for j in jobs] == ["First", "Bad salary", "Third"]
    assert [j.salary for j in jobs] == [GOOD_SALARY, "", GOOD_SALARY]
    assert jobs[1].posted == GOOD_DATE and jobs[1].location == "London"


@pytest.mark.parametrize("literal", ["1e999", "-1e999", "NaN", "Infinity", "-Infinity", "1e20", "-1e20",
                                     "1e308", "123456789012345678901234567890", "-123456789012345678901234567890",
                                     "1" + "0" * 4000, "253402300800000", "-62135596800001", "0.1e-400", "-0.0"])
def test_r6_raw_json_number_literals_in_either_field_never_lose_the_board(literal):
    raw = ('[{"text": "A", "hostedUrl": "https://x/a", "categories": {}, "createdAt": %s,'
           ' "salaryRange": {"min": %s, "max": %s, "currency": "GBP"}},'
           ' {"text": "B", "hostedUrl": "https://x/b", "categories": {}, "createdAt": %d}]') % (
               literal, literal, literal, GOOD_MS)
    jobs = fetch_through_json(raw.encode())
    assert [j.title for j in jobs] == ["A", "B"]
    assert jobs[1].posted == GOOD_DATE
    assert isinstance(jobs[0].posted, str) and isinstance(jobs[0].salary, str)


JSON_DATES = [v for v in IMPOSSIBLE_DATES if not isinstance(v, (bytes, complex, tuple)) and type(v) is not object]


@pytest.mark.parametrize("value", JSON_DATES, ids=lambda v: repr(v)[:30])
def test_r6_every_impossible_date_a_board_can_carry_leaves_the_rest_of_the_board_alone(value):
    """(bytes, complex, tuple and object cannot be written in JSON; the helper test covers them.)"""
    jobs = fetch_through_json(json.dumps([posting("A", createdAt=value), posting("B")]).encode())
    assert [j.title for j in jobs] == ["A", "B"]
    assert jobs[1].posted == GOOD_DATE and jobs[0].posted == ""
    assert jobs[0].salary == GOOD_SALARY


@pytest.mark.parametrize("rng", [r for r in IMPOSSIBLE_SALARIES if isinstance(r, dict)], ids=lambda v: repr(v)[:40])
def test_r6_every_impossible_salary_leaves_the_rest_of_the_board_alone(rng):
    jobs = board([posting("A", salaryRange=rng), posting("B")])
    assert [j.title for j in jobs] == ["A", "B"]
    assert jobs[0].salary == "" and jobs[1].salary == GOOD_SALARY
    assert jobs[0].posted == GOOD_DATE


def test_r6_when_the_salary_range_is_unusable_a_salary_written_in_the_text_is_still_found():
    jobs = board([posting("A", salaryRange={"min": 1e999}, descriptionPlain="Pay is £70,000 - £90,000 a year")])
    assert "70,000" in jobs[0].salary


def test_r6_the_whole_company_is_found_by_scrape_company_with_bad_numbers_in_it():
    body = json.dumps([posting("A", createdAt=1e20), posting("B", salaryRange={"min": 1e999})]).encode()
    session, _ = stub_session({URL: ok(body)})
    name, jobs, note = scraper.scrape_company({"name": "Acme", "ats": "lever", "slug": "acme"}, {}, session)
    assert len(jobs) == 2 and not scraper.is_error_note(note) and note == "lever:acme"


def test_r6_the_other_boards_are_untouched_by_the_change():
    assert scraper.short_date(None) == "" and scraper.short_date("2026-12-01T10:00") == "2026-12-01"


# ==========================================================================
# 4. Findings (strict xfails)
# ==========================================================================
def test_t14r_4_a_yes_no_value_is_not_a_date_or_a_salary():
    assert scraper.iso_from_ms(True) == ""
    assert scraper.iso_from_ms(False) == ""
    assert scraper.lever_salary({"min": True, "max": True}) == ""


@pytest.mark.parametrize("rng", [
    {"min": True}, {"min": False}, {"min": True, "max": 70000}, {"min": 50000, "max": True},
    {"min": 50000, "max": False}, {"min": False, "max": False}, {"min": True, "max": True, "currency": "GBP"},
], ids=repr)
def test_t14r_4_a_yes_no_value_in_either_end_of_the_range_leaves_the_salary_empty(rng):
    assert scraper.lever_salary(rng) == ""


@pytest.mark.parametrize("value", [True, False])
def test_t14r_4_a_yes_no_value_from_a_board_leaves_only_that_field_empty(value):
    jobs = board([posting("A", createdAt=value, salaryRange={"min": value, "max": value, "currency": "GBP"}),
                  posting("B")])
    assert [j.title for j in jobs] == ["A", "B"]
    assert jobs[0].posted == "" and jobs[0].salary == ""
    assert jobs[1].posted == GOOD_DATE and jobs[1].salary == GOOD_SALARY


def test_t14r_4_a_yes_no_salary_range_still_lets_a_salary_in_the_text_be_found():
    jobs = board([posting("A", salaryRange={"min": True}, descriptionPlain="Pay is £70,000 - £90,000 a year")])
    assert "70,000" in jobs[0].salary


def test_t14r_5_a_negative_salary_is_not_shown():
    assert scraper.lever_salary({"min": -5, "max": -1, "currency": "GBP"}) == ""


@pytest.mark.parametrize("rng", [
    {"min": -1}, {"min": -50000, "max": 70000}, {"min": 50000, "max": -1}, {"min": 50000, "max": -70000},
    {"min": "-5", "max": "-1"}, {"min": 50000, "max": "-1"}, {"min": -1.5, "max": 70000}, {"min": 50000, "max": -0.9e3},
    {"min": -(10 ** 30), "max": 10 ** 30}, {"min": -1e20}, {"min": 50000, "max": -1e20, "currency": "USD"},
], ids=repr)
def test_t14r_5_a_negative_amount_at_either_end_leaves_the_salary_empty(rng):
    assert scraper.lever_salary(rng) == ""


@pytest.mark.parametrize("rng,expected", [
    ({"min": 1, "max": 1, "currency": "GBP"}, "£1–£1"),               # the smallest amount still shown
    ({"min": 1, "currency": "GBP"}, "£1–£1"),
    ({"min": 50000, "max": 0, "currency": "GBP"}, "£50,000–£50,000"),     # a top of 0 is no top, as before
    ({"min": "1", "max": "2", "currency": "GBP"}, "£1–£2"),
])
def test_t14r_5_amounts_that_are_not_below_zero_are_shown_as_before(rng, expected):
    assert scraper.lever_salary(rng) == expected


def test_t14r_5_a_negative_salary_from_a_board_leaves_only_that_field_empty():
    jobs = board([posting("A", salaryRange={"min": -5, "max": -1, "currency": "GBP"},
                          descriptionPlain="Pay is £70,000 - £90,000 a year"), posting("B")])
    assert [j.title for j in jobs] == ["A", "B"]
    assert "70,000" in jobs[0].salary and "-" not in jobs[0].salary.replace(" - ", "")
    assert jobs[0].posted == GOOD_DATE and jobs[1].salary == GOOD_SALARY
