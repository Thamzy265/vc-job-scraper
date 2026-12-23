"""M1-14, the reviewer's findings R1 to R10 on the security-review branch: one regression test or more for each.
Offline: fake sessions, and sockets on 127.0.0.1 only."""
import json
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import scraper  # noqa: E402
from test_security_review import SHIPPED, FakeSession  # noqa: E402


def keeps(location, remote=False, cfg=SHIPPED, **lists):
    """Does the location filter keep a role at this place? `lists` replaces lists of the settings."""
    job = scraper.Job(company="a", title="t", location=location, url="", source="s", remote=remote)
    return scraper.location_ok(job, {**cfg, **lists})


# ---- R1: the time for one location must not grow with the square of its length -----------------
@pytest.mark.parametrize("piece", [" ", "us ", "us uk ", "u.s.", "a"])
def test_r1_a_very_long_location_is_judged_at_once(piece):
    location = (piece * 40_000)[:40_000]
    start = time.perf_counter()
    keeps(location, remote=True)
    # a few milliseconds now; with the old code 40,000 spaces took about 20 s and "us us us ..." 2.6 s
    assert time.perf_counter() - start < 1


def test_r1_a_place_within_the_first_10000_characters_still_counts():
    assert scraper.MAX_LOCATION_CHARS == 10_000   # README: "Only the first 10,000 characters ... are read."
    towns = "; ".join(f"Town{i}" for i in range(1000))
    assert 8_000 < len(towns) < 9_900
    assert keeps(f"{towns}; London")
    assert keeps("London; " + towns * 5)
    assert not keeps(towns * 5 + "; London")   # past the limit: not read


# ---- N1: a role listed in many places is read far enough to find a place near the end --------------
# 58 entries as Lever writes them for one role ("allLocations", joined with " / "); the UK is entry 55.
COUNTRIES_58 = [
    "Argentina", "Austria", "Belgium", "Brazil", "Bulgaria", "Canada", "Chile", "Colombia", "Costa Rica", "Croatia",
    "Cyprus", "Czech Republic", "Denmark", "Estonia", "Finland", "France", "Germany", "Greece", "Hungary", "Iceland",
    "India", "Indonesia", "Ireland", "Israel", "Italy", "Japan", "Kenya", "Latvia", "Lithuania", "Luxembourg",
    "Malaysia", "Malta", "Mexico", "Morocco", "Netherlands", "New Zealand", "Nigeria", "Norway", "Peru", "Philippines",
    "Poland", "Portugal", "Romania", "Serbia", "Singapore", "Slovakia", "Slovenia", "South Africa", "South Korea",
    "Spain", "Sweden", "Switzerland", "Turkey", "Ukraine", "United Kingdom", "United States", "Uruguay", "Vietnam",
]


def test_n1_a_role_listed_in_58_countries_is_kept_for_the_uk_near_the_end():
    advert = {"text": "Engineer", "hostedUrl": "https://lv/1", "workplaceType": "remote",
              "categories": {"allLocations": [f"Remote - {c}" for c in COUNTRIES_58]}}
    [job] = scraper.fetch_lever("acme", "Acme", "", FakeSession({"api.lever.co": [advert]}))
    assert len(job.location) > 1_100 and job.location.index("United Kingdom") > 1_050   # past the old cut
    assert scraper.location_ok(job, SHIPPED)


def test_n1_the_same_role_without_the_uk_is_still_left_out():
    location = " / ".join(f"Remote - {c}" for c in COUNTRIES_58 if c != "United Kingdom")
    assert not keeps(location, remote=True)   # it names places, none of them yours: no fallback either


def test_n1_a_long_list_of_places_at_the_limit_is_judged_at_once():
    many = " / ".join(f"Remote - {c}" for c in COUNTRIES_58 * 9)   # about 10,000 characters
    for location in (many, many + " / Remote - United Kingdom", "new south wales " * 700, "us " * 4000):
        start = time.perf_counter()
        keeps(location, remote=True)
        assert time.perf_counter() - start < 0.5   # about 15 ms


def test_r1_a_word_cut_in_half_at_the_limit_is_not_read_as_another_word():
    for start in range(scraper.MAX_LOCATION_CHARS - 12, scraper.MAX_LOCATION_CHARS + 3):
        assert not keeps("x" * (start - 1) + " ukraine" + " y" * 50), start   # not "uk"


def test_r1_a_location_that_was_cut_never_counts_as_naming_no_place():
    """What was not read could name a place, so the fallback for a plain "Remote" does not apply."""
    assert not keeps("Remote" + " " * (2 * scraper.MAX_LOCATION_CHARS) + "Brazil", remote=True)
    assert not keeps("Remote" + " " * (2 * scraper.MAX_LOCATION_CHARS), remote=True)
    assert not keeps("x" * (5 * scraper.MAX_LOCATION_CHARS), remote=True)
    assert keeps("Remote", remote=True)


# ---- N2: a capital code joined to a word by "-" or "/" is a word of the wording, not a place ----------
@pytest.mark.parametrize("location", [
    "REMOTE OR ON-SITE", "HYBRID / ON-SITE", "Hybrid (IN-OFFICE)", "REMOTE/OR/HYBRID",
    "Remote - ON-SITE", "REMOTE/ON-SITE", "Hybrid, IN-OFFICE", "REMOTE OR/HYBRID", "Remote (IN-office)",
])
def test_n2_a_code_joined_to_the_next_word_names_no_place(location):
    assert not scraper.names_a_place(location), location
    assert keeps(location, remote=True)


@pytest.mark.parametrize("location", [
    "Remote - ON", "Remote (IN)", "Remote, OR", "Remote ON", "Portland, OR", "Remote - ON / Hybrid",
    "Remote - IN/ON", "Remote - ON-", "Remote ON/", "Remote - OR -", "Remote, OR/", "Remote - ON / HYBRID",
])
def test_n2_a_code_at_the_end_or_before_a_lone_sign_still_names_a_place(location):
    assert scraper.names_a_place(location), location
    assert not keeps(location, remote=True)


# ---- R2: a listed place can have "and", "or", "/" or "|" in its name -------------------------
@pytest.mark.parametrize("place", ["tyne and wear", "brighton and hove", "stoke/staffs", "here or there", "a|b"])
def test_r2_a_place_with_a_separator_in_its_name_is_found(place):
    assert keeps(f"{place.title()}, England", include_locations=[place], exclude_locations=[])
    assert keeps(f"New York or {place.title()}", include_locations=[place])
    assert not keeps("Elsewhere", include_locations=[place], exclude_locations=[])


def test_r2_an_excluded_place_with_a_separator_in_its_name_hides_the_word_inside_it():
    lists = {"include_locations": ["wear"], "exclude_locations": ["tyne and wear"]}
    assert not keeps("Tyne and Wear", **lists)
    assert keeps("Tyne and Wear; Wear", **lists)   # a second, separate "wear" still counts


@pytest.mark.parametrize("location,remote,expected", [
    ("London or New York", False, True), ("New York or London", False, True), ("London/New York", False, True),
    ("New York | San Francisco", False, False), ("London, UK; Sydney, Australia", False, True),
    ("Sydney, New South Wales; Cardiff, Wales", False, True), ("New South Wales or Sydney", False, False),
    ("Remote or Hybrid", True, True), ("Remote and Anywhere", True, True), ("Remote / Hybrid", True, True),
    ("Remote or Brazil", True, False), ("Remote and Tokyo", True, False), ("Remote or Remote", False, False),
])
def test_r2_locations_that_list_several_places_get_the_same_answer_as_before(location, remote, expected):
    assert keeps(location, remote) is expected


# ---- R3: an excluded word drops a role that names no place, too --------------------------------
@pytest.mark.parametrize("location,word", [
    ("Hybrid", "hybrid"), ("Remote, Hybrid", "hybrid"), ("Anywhere", "anywhere"), ("Remote - Worldwide", "worldwide"),
    ("Remote / Office", "office"), ("Remote", "remote"),
])
def test_r3_an_excluded_word_that_names_no_place_drops_the_remote_role(location, word):
    assert not keeps(location, remote=True, exclude_locations=[word])
    assert keeps(location, remote=True, exclude_locations=["brazil"])   # only because of that word
    assert keeps(location + ", London", remote=True, exclude_locations=[word])   # one good place is still enough


# ---- R4: more wordings that name no place, and abbreviations written with dots --------------------
@pytest.mark.parametrize("location", [
    "Remote-friendly", "Remote friendly", "Remote, Any location", "Anywhere in the world", "Fully distributed team",
    "Work from anywhere in the world", "Remote or on-site, any office",
])
def test_r4_these_wordings_name_no_place(location):
    assert keeps(location, remote=True)
    assert not keeps(location, remote=False)   # the fallback is for remote roles only


@pytest.mark.parametrize("location", ["Any city in Brazil", "Remote-friendly, Tokyo", "The Hague", "Team Brazil"])
def test_r4_a_place_beside_the_new_words_is_still_a_place(location):
    assert not keeps(location, remote=True)


@pytest.mark.parametrize("location,expected", [
    ("Remote, U.K.", True), ("U.K", True), ("London (U.K.)", True), ("Remote - U.K./Ireland", True),
    ("u.k.-based", True), ("Remote, E.U.", True), ("Remote (U.K.), any team", True),
    ("Remote, U.S.", False), ("Remote, U.S.A.", False), ("U.S.-based, Remote", False), ("Remote - Washington D.C.", False),
    ("Remote, U.S. or U.K.", True), ("U.K.Leeds", True),
    ("u.kraine", False), ("Remote, St. Gallen", False),       # not abbreviations
])
def test_r4_abbreviations_with_dots_are_read_without_them(location, expected):
    assert keeps(location, remote=True) is expected


def test_r4_an_abbreviation_with_dots_excludes_the_same_way():
    """"Remote US" hides the included "remote", in every mix of the two spellings."""
    for listed in ("remote us", "remote u.s.", "Remote U.S"):
        for written in ("Remote U.S.", "Remote US", "Remote U.S", "Remote u.s. only"):
            lists = {"include_locations": ["remote"], "exclude_locations": [listed]}
            assert not keeps(written, remote=True, **lists), (listed, written)


def test_r4_a_listed_place_with_dots_is_found_however_it_is_written():
    for listed in ("uk", "u.k.", "U.K"):
        for written in ("Remote, U.K.", "Remote, UK", "U.K"):
            assert keeps(written, include_locations=[listed]), (listed, written)


# ---- R6: an impossible date or salary number leaves only that field empty ------------------------
# json.loads gives a float for 1e20, infinity for 1e999 and "Infinity", and "not a number" for NaN.
BAD_NUMBERS = ["1e20", "-1e20", "1e999", "-1e999", "Infinity", "NaN", "9" * 400, "-" + "9" * 400]


def lever_board(**bad):
    """What fetch_lever gets: a good advert, one with the given raw JSON in it, and another good one."""
    good = '{"text": "Good %d", "hostedUrl": "https://lv/%d", "createdAt": 1764547200000, "categories": {}}'
    odd = '{"text": "Odd", "hostedUrl": "https://lv/9", "categories": {}, %s}' % ", ".join(
        f'"{k}": {v}' for k, v in bad.items())
    board = json.loads("[%s, %s, %s]" % (good % (1, 1), odd, good % (2, 2)))
    return scraper.fetch_lever("acme", "Acme", "", FakeSession({"api.lever.co": board}))


@pytest.mark.parametrize("number", BAD_NUMBERS)
def test_r6_an_impossible_date_leaves_only_the_date_empty(number):
    jobs = lever_board(createdAt=number, salaryRange='{"min": 50000, "max": 60000, "currency": "GBP"}')
    assert [j.title for j in jobs] == ["Good 1", "Odd", "Good 2"]
    assert [j.posted for j in jobs] == ["2025-12-01", "", "2025-12-01"]
    assert jobs[1].salary == "£50,000–£60,000"


@pytest.mark.parametrize("number", ["1e999", "-1e999", "Infinity", "NaN"])
@pytest.mark.parametrize("end", ["min", "max"])
def test_r6_an_impossible_salary_leaves_only_the_salary_empty(number, end):
    rng = {"min": "50000", "max": "60000", "currency": '"GBP"', end: number}
    jobs = lever_board(createdAt="1764547200000",
                       salaryRange="{%s}" % ", ".join(f'"{k}": {v}' for k, v in rng.items()))
    assert [(j.title, j.posted, j.salary) for j in jobs] == [
        ("Good 1", "2025-12-01", ""), ("Odd", "2025-12-01", ""), ("Good 2", "2025-12-01", "")]


def test_r6_a_date_the_system_cannot_convert_is_empty_too(monkeypatch):
    """Windows (and some C libraries) raise OSError for a number they cannot turn into a date."""
    class Clock:
        @staticmethod
        def fromtimestamp(*a, **k):
            raise OSError(22, "Invalid argument")
    monkeypatch.setattr(scraper, "datetime", Clock)
    assert scraper.iso_from_ms(-1) == ""
