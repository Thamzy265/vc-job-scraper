"""M1-5 (report links are web links only) and M1-8 (CSV is safe in a spreadsheet)."""
import csv
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import scraper  # noqa: E402

STATS = {"date": "2026-12-09", "matched": 1, "new": 0, "companies_ok": 1, "total": 1}


def job(**kw):
    base = dict(company="Acme", title="Engineer", location="London", url="https://x.test/1",
                source="greenhouse", backers="VC", team="Eng", salary="", posted="2026-12-01",
                matched="python", score=7, is_new=False, remote=False)
    base.update(kw)
    return scraper.Job(**base)


def html_for(jobs, tmp_path):
    scraper.write_html(jobs, tmp_path / "r.html", STATS)
    return (tmp_path / "r.html").read_text(encoding="utf-8")


def rows_for(jobs, tmp_path):
    scraper.write_csv(jobs, tmp_path / "j.csv")
    with (tmp_path / "j.csv").open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


# ---- M1-5 ----------------------------------------------------------------
@pytest.mark.parametrize("url", [
    "javascript:alert(1)", "JavaScript:alert(1)", " javascript:alert(1)", "\tjavascript:alert(1)",
    "\x01javascript:alert(1)", "java\tscript:alert(1)", "data:text/html,x", "mailto:a@b.c",
    "ftp://x/y", "//evil.test/x", "/relative", "", "httpx://x", "http:/x",
])
def test_non_web_url_is_plain_title_and_row_kept(tmp_path, url):
    page = html_for([job(url=url, title="Plain Title")], tmp_path)
    body = page.split("<tbody")[1]
    assert "<a " not in body and "href" not in body
    assert "Plain Title" in body


@pytest.mark.parametrize("url", ["http://x.test/1", "https://x.test/1", "HTTPS://X.TEST/1", "Http://x.test"])
def test_web_url_keeps_new_tab_link(tmp_path, url):
    page = html_for([job(url=url)], tmp_path)
    assert re.search(r'<a href="[^"]+" target="_blank" rel="noopener noreferrer">Engineer'
                     r'<span class="sr"> \(opens in a new tab\)</span></a>', page)


def test_unlinked_title_is_escaped(tmp_path):
    page = html_for([job(url="javascript:1", title="<b>x</b>")], tmp_path)
    assert "&lt;b&gt;x&lt;/b&gt;" in page and "<b>x</b>" not in page


# ---- M1-8 ----------------------------------------------------------------
@pytest.mark.parametrize("ch", ["=", "+", "-", "@", "\t", "\r"])
def test_dangerous_leading_char_gets_quote(tmp_path, ch):
    row = rows_for([job(title=f"{ch}cmd", company=f"{ch}co", team=f"{ch}t")], tmp_path)[0]
    assert row["title"] == f"'{ch}cmd"
    assert row["company"] == f"'{ch}co"
    assert row["team"] == f"'{ch}t"


def test_ordinary_row_unchanged_and_numbers_not_quoted(tmp_path):
    row = rows_for([job(score=-3, is_new=True, remote=True)], tmp_path)[0]
    assert row["score"] == "-3" and row["is_new"] == "True" and row["remote"] == "True"
    assert row["title"] == "Engineer" and row["company"] == "Acme" and row["location"] == "London"


def test_job_objects_not_modified(tmp_path):
    j = job(title="=x")
    rows_for([j], tmp_path)
    assert j.title == "=x"


# ---- F1: a non-web url in the CSV is quoted like other text; web urls stay exact ----
@pytest.mark.parametrize("ch", ["=", "+", "-", "@"])
def test_non_web_url_in_csv_gets_quote(tmp_path, ch):
    row = rows_for([job(url=f"{ch}HYPERLINK(1)")], tmp_path)[0]
    assert row["url"] == f"'{ch}HYPERLINK(1)"


def test_https_url_in_csv_unchanged(tmp_path):
    url = "https://x.test/a?b=1&c=-2"
    assert rows_for([job(url=url)], tmp_path)[0]["url"] == url


# ---- R1: no cell may start with a formula character, even after a split on ";" "," or a line break ----
TRIGGERS = ("=", "+", "-", "@", "\t", "\r")
HOSTILE = [
    "x;=cmd|' /C calc'!A0;y", "a\n=1+1", "Eng; +SUM(1)", "x,+1", "x;  -1", "x\r\n@a", "x\r=1",
    "x;\t=1", "x,,=1", "=a;=b", "\n=1", "x;\"=1", "x;;=1",
]


def raw_cells(path, seps):
    """Read the written file the way a spreadsheet in a ";" (or ",") locale does: split on CR/LF,
    then on the separator, with no quote handling; strip leading spaces and a leading double quote."""
    text = path.read_text(encoding="utf-8")
    cells = []
    for line in re.split(r"[\r\n]", text):
        for cell in re.split(seps, line):
            cell = cell.lstrip(" ")
            cells.append(cell[1:].lstrip(" ") if cell.startswith('"') else cell)
    return cells


@pytest.mark.parametrize("seps", [";", ","])
@pytest.mark.parametrize("value", HOSTILE)
@pytest.mark.parametrize("field", ["title", "company", "team", "url"])
def test_no_split_cell_starts_with_formula_char(tmp_path, seps, value, field):
    if field == "url":
        value = "ftp://" + value
    scraper.write_csv([job(**{field: value})], tmp_path / "j.csv")
    bad = [c for c in raw_cells(tmp_path / "j.csv", seps) if c.startswith(TRIGGERS)]
    assert bad == []


@pytest.mark.parametrize("title,expected", [
    ("x;=cmd|' /C calc'!A0;y", "x;'=cmd|' /C calc'!A0;y"),
    ("a\n=1+1", "a\n'=1+1"),
    ("Eng; +SUM(1)", "Eng;' +SUM(1)"),
    ("x,+1", "x,'+1"),
    ("=x;=y", "'=x;'=y"),
])
def test_apostrophe_goes_right_after_the_separator(tmp_path, title, expected):
    assert rows_for([job(title=title)], tmp_path)[0]["title"] == expected


@pytest.mark.parametrize("title", [
    "Senior Engineer - Platform", "C-level; ops", "a=b", "x, y", "x\nPlatform", "e-mail@work", "a ;b",
])
def test_ordinary_text_not_quoted(tmp_path, title):
    assert rows_for([job(title=title)], tmp_path)[0]["title"] == title


def test_comma_then_hyphen_title_is_quoted(tmp_path):
    # Known cost of the rule: a separator followed directly by "-" gets an apostrophe.
    assert rows_for([job(title="Engineer, -Platform")], tmp_path)[0]["title"] == "Engineer,' -Platform"


def test_non_web_url_with_separator_formula_is_quoted(tmp_path):
    assert rows_for([job(url="ftp://x;=1")], tmp_path)[0]["url"] == "ftp://x;'=1"


def test_web_url_stays_linkable_but_separator_is_percent_encoded(tmp_path):
    row = rows_for([job(url="https://x.test/a;=1,-2?q=a-b")], tmp_path)[0]
    assert row["url"] == "https://x.test/a%3B=1%2C-2?q=a-b"
    assert rows_for([job(url="https://x.test/a;b,c")], tmp_path)[0]["url"] == "https://x.test/a;b,c"


# ---- R4: stray whitespace around a real link is trimmed ----
def test_url_whitespace_trimmed_and_linked(tmp_path):
    j = job(url="  https://x.test/1 \t\n\r\f")
    assert j.url == "https://x.test/1"
    assert 'href="https://x.test/1"' in html_for([j], tmp_path)


def test_control_char_before_scheme_still_not_linked(tmp_path):
    assert "href" not in html_for([job(url="\x01https://x.test/1")], tmp_path).split("<tbody")[1]


# ---- N3: NUL must not hide a formula start ----
@pytest.mark.parametrize("seps", [";", ","])
@pytest.mark.parametrize("field,value", [
    ("title", "\x00=1"), ("title", "a;\x00=1"), ("title", "a\n\x00=1"),
    ("url", "https://x.test/a;\x00=1"), ("url", "ftp://\x00;\x00=1"),
])
def test_nul_before_formula_char_is_neutralised(tmp_path, seps, field, value):
    scraper.write_csv([job(**{field: value})], tmp_path / "j.csv")
    raw = (tmp_path / "j.csv").read_text(encoding="utf-8")
    assert "\x00" not in raw
    bad = [c for c in raw_cells(tmp_path / "j.csv", seps) if c.startswith(TRIGGERS)]
    assert bad == []


def test_nul_removed_from_job_text_and_html(tmp_path):
    j = job(title="Eng\x00ineer", url="https://x.test/\x001")
    assert j.title == "Engineer" and j.url == "https://x.test/1"
    assert "\x00" not in html_for([j], tmp_path)
