"""Edge, failure and abuse cases for M1-5 (web links only) and M1-8 (CSV safe in a spreadsheet).

Independent of tests/test_safe_output.py. Written by the tester.
"""
import csv
import html as htmllib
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


def page_for(jobs, tmp_path):
    scraper.write_html(jobs, tmp_path / "r.html", STATS)
    return (tmp_path / "r.html").read_text(encoding="utf-8")


def tbody(page):
    return page.split('<tbody id="data">')[1].split("</tbody>")[0]


def csv_text(jobs, tmp_path):
    scraper.write_csv(jobs, tmp_path / "j.csv")
    return (tmp_path / "j.csv").read_text(encoding="utf-8")


def csv_rows(jobs, tmp_path):
    scraper.write_csv(jobs, tmp_path / "j.csv")
    with (tmp_path / "j.csv").open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


# ---------------------------------------------------------------- M1-5: is_web_url
@pytest.mark.parametrize("url", [
    "javascript:alert(1)", "JaVaScRiPt:alert(1)", "JAVASCRIPT:alert(1)",
    "data:text/html;base64,PHNjcmlwdD4=", "vbscript:msgbox(1)", "file:///etc/passwd",
    " https://x.test", "\thttps://x.test", "\nhttps://x.test", "\r\nhttps://x.test",
    "\x00https://x.test", "\x0bhttps://x.test", " https://x.test", "﻿https://x.test",
    "//evil.example", "///evil.example", "\\\\evil.example", "http:", "https:", "http:/x", "http:x",
    "htp://x", "httpss://x", "ＨＴＴＰＳ://x.test", "ｈttps://x.test",
    "", "   ", "None", "x.test/https://", "mailto:https://x",
])
def test_is_web_url_rejects(url):
    assert scraper.is_web_url(url) is False


@pytest.mark.parametrize("url", [
    "http://x.test", "https://x.test/p?q=1#f", "HTTPS://X.TEST", "HtTpS://x.test", "hTTp://x.test",
])
def test_is_web_url_accepts(url):
    assert scraper.is_web_url(url) is True


def test_is_web_url_scheme_only_is_linkable_but_harmless():
    # "https://" alone starts with the scheme, so it is linked; the browser treats it as an
    # invalid web address, not code. Locks current behaviour.
    assert scraper.is_web_url("https://") is True


def test_job_with_none_url_is_unlinked_not_a_crash(tmp_path):
    body = tbody(page_for([job(url=None, title="NoUrl")], tmp_path))
    assert "NoUrl" in body and "<a " not in body


@pytest.mark.parametrize("url", ["javascript:alert(1)", "JaVaScRiPt:alert(1)", "data:text/html,x",
                                 "vbscript:x", "\x01https://x.test", "\x0bhttps://x.test",
                                 "//evil.example",
                                 "", "http:", "https:/x"])
def test_report_drops_link_but_keeps_row_and_url_never_appears(tmp_path, url):
    page = page_for([job(url=url, title="Keep Me", company="Co")], tmp_path)
    body = tbody(page)
    assert "<a " not in body and "href" not in body and "opens in a new tab" not in body
    assert body.count("<tr ") == 1
    assert "Keep Me" in body and "Co" in body
    if url.strip():
        assert htmllib.escape(url) not in body


def test_report_whole_page_has_no_href_when_all_unsafe(tmp_path):
    page = page_for([job(url="javascript:1"), job(url="//e.test", title="B")], tmp_path)
    assert "href" not in page
    assert tbody(page).count("<tr ") == 2


@pytest.mark.parametrize("url", ['https://x.test/"onmouseover="alert(1)',
                                 "https://x.test/'onfocus='alert(1)",
                                 "https://x.test/<script>alert(1)</script>",
                                 'https://x.test/"><img src=x onerror=alert(1)>'])
def test_link_url_is_escaped_and_cannot_break_attribute(tmp_path, url):
    body = tbody(page_for([job(url=url)], tmp_path))
    m = re.search(r'<a href="([^"]*)" target="_blank" rel="noopener noreferrer">', body)
    assert m, body
    assert htmllib.unescape(m.group(1)) == url
    for bad in ("<script", "<img", '"onmouseover', "'onfocus"):
        assert bad not in body
    assert "<a " in body and body.count("<a ") == 1


def test_real_link_keeps_new_tab_text_and_noopener(tmp_path):
    body = tbody(page_for([job(url="HTTPS://X.TEST/1")], tmp_path))
    assert 'rel="noopener noreferrer"' in body and 'target="_blank"' in body
    assert '<span class="sr"> (opens in a new tab)</span>' in body


def test_mixed_rows_only_unsafe_one_unlinked(tmp_path):
    body = tbody(page_for([job(url="https://ok.test/1", title="Good"),
                           job(url="javascript:1", title="Bad")], tmp_path))
    assert body.count("<a ") == 1 and body.count("<tr ") == 2
    assert "Good<span" in body and "Bad" in body
    assert ">Bad<span" not in body


def test_title_markup_escaped_in_both_linked_and_unlinked(tmp_path):
    body = tbody(page_for([job(url="https://x.test", title="<i>a</i>"),
                           job(url="data:x", title="<u>b</u>")], tmp_path))
    assert "<i>" not in body and "<u>" not in body
    assert "&lt;i&gt;a&lt;/i&gt;" in body and "&lt;u&gt;b&lt;/u&gt;" in body


def test_url_is_only_rendered_in_the_role_link(tmp_path):
    """No other place in the report renders j.url: no header, company or footer link."""
    marker = "https://marker.test/UNIQUE"
    page = page_for([job(url=marker)], tmp_path)
    assert page.count(marker) == 1
    assert page.count("href=") == 1
    # unsafe url appears nowhere at all
    page2 = page_for([job(url="javascript:UNIQUE1")], tmp_path)
    assert "UNIQUE1" not in page2 and "href" not in page2


def test_only_one_href_in_scraper_source():
    """Guard: scraper.py must contain exactly one href. If this fails, a new link was added: send
    any link built from job data through is_web_url (and csv_url for the CSV) before rendering it,
    then update this count."""
    src = (Path(scraper.__file__)).read_text(encoding="utf-8")
    assert len(re.findall(r"href\s*=", src)) == 1, (
        "scraper.py has a new href. Send any link built from data through is_web_url "
        "(unsafe schemes must be shown as plain text), then update this count.")


# ---------------------------------------------------------------- M1-8: csv_safe
@pytest.mark.parametrize("value,expected", [
    ("=", "'="), ("+", "'+"), ("-", "'-"), ("@", "'@"), ("\t", "'\t"), ("\r", "'\r"),
    ("-1", "'-1"), ("+44 20 7946 0000", "'+44 20 7946 0000"),
    ("=cmd|' /C calc'!A0", "'=cmd|' /C calc'!A0"),
    ('=HYPERLINK("http://evil.test","x")', "'" + '=HYPERLINK("http://evil.test","x")'),
    ("@SUM(1+1)*cmd|' /C calc'!A0", "'@SUM(1+1)*cmd|' /C calc'!A0"),
    ("\t=1+1", "'\t'=1+1"), ("\r=1+1", "'\r'=1+1"),   # CR starts a new line: apostrophe after it too
])
def test_csv_safe_quotes_dangerous_text(value, expected):
    assert scraper.csv_safe(value) == expected


@pytest.mark.parametrize("value", [
    "", "Engineer", "a=b", "a+b", "x-y", "me@x.test", "'=already", " =1",
    "＝1+1", "＋1", "－1", "＠x",  # fullwidth = + - @: Excel does not run these
    "− 5", "1-2",
])
def test_csv_safe_leaves_safe_text_alone(value):
    assert scraper.csv_safe(value) == value


@pytest.mark.parametrize("value", [None, 0, 7, -3, 2.5, True, False, [], {}])
def test_csv_safe_leaves_non_strings_untouched(value):
    out = scraper.csv_safe(value)
    assert out == value and type(out) is type(value)


def test_csv_safe_does_not_double_quote_twice_per_call():
    once = scraper.csv_safe("=1")
    assert once == "'=1"
    assert scraper.csv_safe(once) == once  # a quoted value starts with ' so is not re-quoted


# ---------------------------------------------------------------- M1-8: write_csv
def test_every_text_column_except_url_is_protected(tmp_path):
    j = job(company="=c", title="+t", location="-l", salary="@s", matched="\tm", team="\rt",
            backers="=b", posted="-p", source="@src")
    row = csv_rows([j], tmp_path)[0]
    for col in ("company", "title", "location", "salary", "matched", "team", "backers",
                "posted", "source"):
        assert row[col].startswith("'"), col


def test_numbers_and_flags_unchanged_in_raw_csv(tmp_path):
    text = csv_text([job(score=-5, is_new=True, remote=False)], tmp_path)
    data_line = text.splitlines()[1]
    assert data_line.startswith("True,-5,")  # no quote before the negative score
    assert "'-5" not in text and "'True" not in text and "'False" not in text


def test_zero_and_positive_score_unchanged(tmp_path):
    rows = csv_rows([job(score=0), job(score=12)], tmp_path)
    assert [r["score"] for r in rows] == ["0", "12"]


def test_empty_and_none_fields_stay_empty(tmp_path):
    row = csv_rows([job(salary="", team=None, backers=None)], tmp_path)[0]
    assert row["salary"] == "" and row["team"] == "" and row["backers"] == ""


def test_fullwidth_and_spaced_formula_not_quoted_in_file(tmp_path):
    row = csv_rows([job(title="＝1+1", location=" =1", team="a\n b")], tmp_path)[0]
    assert row["title"] == "＝1+1" and row["location"] == " =1" and row["team"] == "a\n b"


def test_only_equals_sign_value(tmp_path):
    assert csv_rows([job(title="=")], tmp_path)[0]["title"] == "'="


def test_round_trip_with_commas_quotes_newlines(tmp_path):
    jobs = [job(title='=SUM(A1,B1) "x"\nline2', company="Smith, Jones & Co", team="-a,b",
                location="Ünïcode – Zürich"),
            job(title="Plain, with comma", location="Paris")]
    rows = csv_rows(jobs, tmp_path)
    assert len(rows) == 2
    assert rows[0]["title"] == "'" + '=SUM(A1,B1) "x"\nline2'
    assert rows[0]["company"] == "Smith, Jones & Co"
    assert rows[0]["team"] == "'-a,b"
    assert rows[0]["location"] == "Ünïcode – Zürich"
    assert rows[1]["title"] == "Plain, with comma"


def test_header_row_and_column_order_unchanged(tmp_path):
    first = csv_text([job()], tmp_path).splitlines()[0]
    assert first.split(",") == scraper.CSV_FIELDS


def test_empty_job_list_writes_header_only(tmp_path):
    assert csv_text([], tmp_path).splitlines() == [",".join(scraper.CSV_FIELDS)]


def test_write_csv_does_not_mutate_jobs(tmp_path):
    j = job(title="=x", company="-y", team="@z")
    csv_rows([j], tmp_path)
    assert (j.title, j.company, j.team) == ("=x", "-y", "@z")


@pytest.mark.parametrize("u", ["https://x.test/?a=b", "HTTPS://X.TEST/=1", "HtTp://x.test/-1",
                               "http://x.test/@y", "https://x.test/a,b\"c"])
def test_web_url_column_unchanged(u, tmp_path):
    """Rule (F1 fix): a url that passes is_web_url is written unchanged."""
    assert csv_rows([job(url=u)], tmp_path)[0]["url"] == u


@pytest.mark.parametrize("u,expected", [
    ('=HYPERLINK("http://evil.test")', "'" + '=HYPERLINK("http://evil.test")'),
    ("+1", "'+1"), ("-1", "'-1"), ("@x", "'@x"),
    ("\thttps://x.test", "https://x.test"),            # R4: trimmed, then a web url, unchanged
    ("\r=1", "'=1"),                                   # R4: trimmed, then quoted
    ("\x01=1", "\x01=1"),                              # control char first: not a trigger char
    ("javascript:x;=1", "javascript:x;'=1"),           # R1 (redone): apostrophe right after ;
    ("javascript:alert(1)", "javascript:alert(1)"),   # not a trigger char: no quote
    (" =x", "'=x"),                                    # R4: trimmed first, then quoted
    ("//evil.example", "//evil.example"),
    ("", ""),
])
def test_non_web_url_column_follows_csv_safe(u, expected, tmp_path):
    assert csv_rows([job(url=u)], tmp_path)[0]["url"] == expected
    trimmed = u.strip(" \t\n\r\f")
    assert expected == (trimmed if scraper.is_web_url(trimmed) else scraper.csv_safe(trimmed))


def test_url_column_round_trip_mixed_rows(tmp_path):
    urls = ["https://ok.test/a,b", "=cmd|' /C calc'!A0", "HTTPS://X.TEST/?q=\"1\"", "\t=1", "", "x;=1"]
    rows = csv_rows([job(url=u) for u in urls], tmp_path)
    assert [r["url"] for r in rows] == [
        "https://ok.test/a,b", "'=cmd|' /C calc'!A0", "HTTPS://X.TEST/?q=\"1\"", "'=1", "", "x;'=1"]


def test_url_with_comma_quote_round_trips(tmp_path):
    u = 'https://x.test/a,b"c'
    assert csv_rows([job(url=u)], tmp_path)[0]["url"] == u


# ---------------------------------------------------------------- R4: url trimming
@pytest.mark.parametrize("raw", [" https://x.test", "\thttps://x.test", "\nhttps://x.test",
                                 "\r\nhttps://x.test\r\n", "\fhttps://x.test "])
def test_whitespace_around_web_url_is_trimmed_and_linked(tmp_path, raw):
    assert job(url=raw).url == "https://x.test"
    body = tbody(page_for([job(url=raw)], tmp_path))
    assert 'href="https://x.test"' in body


def test_nul_is_removed_from_url_so_a_nul_led_web_url_is_linked(tmp_path):
    """N3: NUL is stripped from every Job text field, so "\\x00https://x.test" becomes a web url."""
    assert job(url="\x00https://x.test").url == "https://x.test"
    assert 'href="https://x.test"' in tbody(page_for([job(url="\x00https://x.test")], tmp_path))


def test_trim_does_not_remove_control_chars_or_nbsp():
    assert job(url="\x01https://x.test").url == "\x01https://x.test"
    assert job(url="\u00a0https://x.test").url.startswith("\u00a0")


# ---------------------------------------------------------------- R1: formula after a separator
@pytest.mark.parametrize("value", [
    "a;b", "a; b=c", "a;x=1", "a, b", "R&D, London", "a;b;c", "C++; F#", "Node.js, Go; Rust",
    "a;\u00a0=1", "a;\x0b=1", "a=1", "a-b, c-d", "0-1", "a;\uff1d1", "a ;b=1", "1,000-2,000",
])
def test_separator_without_formula_start_is_not_quoted(value):
    assert scraper.csv_safe(value) == value


@pytest.mark.parametrize("u,expected", [
    ("https://x.test/p?a=1;=2", "https://x.test/p?a=1%3B=2"),
    ("https://x.test/p?a=1,=2", "https://x.test/p?a=1%2C=2"),
    ("https://x.test/p?a=1;   =2", "https://x.test/p?a=1%3B   =2"),
    ("https://x.test/p?a=1;;=2", "https://x.test/p?a=1;%3B=2"),
    ("https://x.test/p?a=1;b=2", "https://x.test/p?a=1;b=2"),
    ("https://x.test/p?q=a,b", "https://x.test/p?q=a,b"),
])
def test_web_url_only_separator_before_formula_is_encoded(tmp_path, u, expected):
    got = csv_rows([job(url=u)], tmp_path)[0]["url"]
    assert got == expected
    assert scraper.is_web_url(got)
    from urllib.parse import urlsplit
    a, b = urlsplit(u), urlsplit(got)
    assert (a.scheme, a.netloc, a.path) == (b.scheme, b.netloc, b.path)


def test_web_url_with_encoded_separator_round_trips_and_is_not_quoted(tmp_path):
    u = "https://x.test/p?a=1;=2&b=\"q\",=z"
    got = csv_rows([job(url=u), job(url="https://x.test/plain")], tmp_path)
    assert got[0]["url"] == "https://x.test/p?a=1%3B=2&b=\"q\"%2C=z"
    assert got[1]["url"] == "https://x.test/plain"
    assert not got[0]["url"].startswith("'")


def test_web_url_newline_before_formula_does_not_break_row(tmp_path):
    rows = csv_rows([job(url="https://x.test/a\n=1"), job(title="Second")], tmp_path)
    assert len(rows) == 2 and rows[1]["title"] == "Second"
    assert rows[0]["url"] == "https://x.test/a%0A=1"


# ---------------------------------------------------------------- false positives on real-looking data
REAL_TITLES = [
    "Senior Software Engineer (Backend)", "Elixir Developer", "Full-Stack Engineer - Payments",
    "Staff Engineer, Platform", "Mobile Engineer (iOS/Android) - London", "Backend Engineer, Python; Go",
    "Machine Learning Engineer (NLP)", "Software Engineer II", "Engineering Manager, Data",
    "Senior Frontend Engineer – React", "C++ Developer", "Node.js / TypeScript Engineer",
    "DevOps Engineer (AWS, Kubernetes)", "Site Reliability Engineer - EMEA", "Product Engineer (Remote, EU)",
    "Senior Engineer, Risk & Fraud", "Data Engineer; Analytics", "Tech Lead - Mobile, Growth",
    "Software Engineer, Infrastructure (Remote - UK)", "Engineer (Fixed-term, 6-month)",
]
REAL_LOCATIONS = ["London, UK", "Remote - Europe", "Berlin; Remote", "London, United Kingdom; Paris, France",
                  "Remote, EU", "New York, NY", "UK-Remote", "Hybrid - London"]


def _tests_fixture_titles():
    """Titles and locations written as string literals in the existing test files."""
    out = set()
    for f in Path(__file__).parent.glob("test_*.py"):
        if f.name == Path(__file__).name:
            continue
        for m in re.finditer(r"""title\s*=\s*["']([^"']+)["']""", f.read_text(encoding="utf-8")):
            out.add(m.group(1))
    return sorted(out)


def test_real_looking_titles_are_not_quoted():
    quoted = [t for t in REAL_TITLES + REAL_LOCATIONS if scraper.csv_safe(t) != t]
    assert quoted == []


def test_titles_in_existing_test_fixtures_are_not_quoted_unless_deliberately_hostile():
    titles = _tests_fixture_titles()
    assert titles, "no fixture titles found"
    quoted = [t for t in titles if scraper.csv_safe(t) != t]
    hostile = [t for t in quoted if re.match(r"^\s*[=+\-@]", t) or re.search(r"[;,\r\n]\s*[=+\-@]", t)]
    assert quoted == hostile  # every quoted title really does contain a formula start
    assert len(quoted) <= 3, quoted


def test_known_false_positive_comma_then_plus_or_minus_gets_an_apostrophe():
    """Cost of R1: "Engineer, +1 year" becomes "Engineer,' +1 year" (the apostrophe is visible in a
    spreadsheet cell only as text; harmless). Info-level: rare."""
    assert scraper.csv_safe("QA Engineer, +1 year contract") == "QA Engineer,' +1 year contract"
    assert scraper.csv_safe("Engineer, -level 2") == "Engineer,' -level 2"


# ---------------------------------------------------------------- R1 (redone): what a spreadsheet sees
TRIGGERS = "=+-@\t\r"
NUMBER = re.compile(r"^[+-]?\d+(\.\d+)?$")


def spreadsheet_cells(raw: str, seps=";,"):
    """What a spreadsheet in a ';' (or ',') locale sees: split the raw file on CR/LF, then on every
    separator, with NO quote handling. Every piece is a cell."""
    cells = []
    for line in re.split(r"\r\n|\r|\n", raw):
        cells.extend(re.split("[" + re.escape(seps) + "]", line))
    return cells


def dangerous_cells(raw: str, seps=";,"):
    out = []
    for c in spreadsheet_cells(raw, seps):
        if NUMBER.match(c):          # a plain number such as a score of -5 is not a formula
            continue
        t = c.lstrip(" \x00")     # LibreOffice ignores a NUL before the formula start
        if t[:1] and t[0] in TRIGGERS:
            out.append(c)
    return out


HOSTILE = [
    "a;=1", "a;   =1", "a;\t=1", "a,=1", "a, +1", "a;-1", "a;@x", "a\n=1", "a\r\n=1", "a\n  =1",
    "x;;=1", "x;;;   @x", "ok;fine;=cmd", "ok,fine;  -2", "a;\r=1", ";=1", ",=1", "\n=1", "a;  \t+1",
    "=1", "+1", "-1", "@x", "\t=1", "\r=1", "\r\n=1", "x;=1;=2;+3", "a\n\n=1", "a;\n=1", "a\r\r=1",
    "=cmd|' /C calc'!A0;=1", "a;@SUM(1)", "a,\t\t=1", 'a;"=1', 'a,"=1"', '"=1', "a;'=1", "a; ' =1",
    "\x00=1", "a;\x00=1", "https://x.test/a;\x00=1", "a;\x00 =1", "a;\x00\x00+1",
]


@pytest.mark.parametrize("value", HOSTILE)
def test_no_spreadsheet_cell_starts_with_a_formula_trigger_in_any_text_column(tmp_path, value):
    """The test that catches a protection that only guards the start of the whole cell."""
    raw = csv_text([job(title=value, company=value, location=value, team=value, salary=value,
                        backers=value, matched=value, posted=value, source=value)], tmp_path)
    assert dangerous_cells(raw) == [], raw


@pytest.mark.parametrize("value", HOSTILE)
def test_no_spreadsheet_cell_starts_with_a_formula_trigger_in_the_url_column(tmp_path, value):
    raw = csv_text([job(url=value)], tmp_path)
    assert dangerous_cells(raw) == [], raw


@pytest.mark.parametrize("value", ["https://x.test/a;=1", "https://x.test/a,+1", "HTTPS://X.TEST/a;  @x",
                                   "https://x.test/a\n=1", "https://x.test/a;;=1"])
def test_no_spreadsheet_cell_starts_with_a_formula_trigger_in_a_web_url(tmp_path, value):
    raw = csv_text([job(url=value)], tmp_path)
    assert dangerous_cells(raw) == [], raw


def test_helper_would_have_caught_the_first_fix(tmp_path):
    """Self-check of the helper: the first R1 fix gave "'x;=cmd". Its second cell starts with =."""
    assert dangerous_cells("'x;=cmd\r\n") == ["=cmd"]
    assert dangerous_cells("x;'=cmd\r\n") == []
    assert dangerous_cells("a\r\n=1\r\n") == ["=1"]
    assert dangerous_cells("is_new,score\r\nTrue,-5\r\n") == []


@pytest.mark.parametrize("value,expected", [
    ("a;=1", "a;'=1"), ("a;   =1", "a;'   =1"), ("a;\t=1", "a;'\t'=1"), ("a,=1", "a,'=1"),
    ("a, +1", "a,' +1"), ("a;-1", "a;'-1"), ("a;@x", "a;'@x"), ("a\n=1", "a\n'=1"),
    ("a\r\n=1", "a\r\n'=1"), ("a\n  =1", "a\n'  =1"), ("x;;=1", "x;;'=1"),
    ("x;;;   @x", "x;;;'   @x"), ("ok;fine;=cmd", "ok;fine;'=cmd"), ("ok,fine;  -2", "ok,fine;'  -2"),
    ("a;\r=1", "a;'\r'=1"), (";=1", ";'=1"), ("\n=1", "\n'=1"), ("=a;=b", "'=a;'=b"),
    ("x;=1;=2", "x;'=1;'=2"), ("Eng; +SUM(1)", "Eng;' +SUM(1)"), ("a;'=1", "a;'=1"),
])
def test_apostrophe_goes_right_after_each_separator(value, expected):
    assert scraper.csv_safe(value) == expected


@pytest.mark.parametrize("value", HOSTILE)
def test_csv_safe_is_idempotent(value):
    once = scraper.csv_safe(value)
    assert scraper.csv_safe(once) == once


def test_only_third_segment_dangerous_in_file(tmp_path):
    v = "alpha;beta;=cmd|' /C calc'!A0"
    row = csv_rows([job(team=v, title="a,b,-3")], tmp_path)[0]
    assert row["team"] == "alpha;beta;'=cmd|' /C calc'!A0"
    assert row["title"] == "a,b,'-3"


def test_line_break_then_formula_round_trips_with_apostrophe(tmp_path):
    v = "line one\n=HYPERLINK(\"x\")"
    assert csv_rows([job(title=v)], tmp_path)[0]["title"] == "line one\n'=HYPERLINK(\"x\")"


def test_crlf_row_terminator_is_not_mistaken_for_a_cell_break(tmp_path):
    raw = csv_text([job(title="plain", score=-5), job(title="-x")], tmp_path)
    assert dangerous_cells(raw) == []
    assert len(csv_rows([job(title="plain"), job(title="-x")], tmp_path)) == 2


def test_separator_inside_quoted_field_followed_by_quote_formula(tmp_path):
    """The csv module wraps a field with a separator in quotes and doubles inner quotes: 'a;"=1'
    is written as "a;""=1". Naive splitting must still show no cell starting with a trigger."""
    for v in ('a;"=1', 'a,"=1"', '"=1', 'x;"+1', 'x, "=1'):
        raw = csv_text([job(title=v)], tmp_path)
        assert dangerous_cells(raw) == [], (v, raw)
        assert csv_rows([job(title=v)], tmp_path)[0]["title"] == v  # no trigger after sep: unchanged


# Separators the CSV rule does not cover. A user would have to pick tab or | by hand in an import
# wizard; the file is a comma-separated file. Pinned as current behaviour (Info finding).
@pytest.mark.parametrize("sep", ["|", " "])   # tab is covered since M1-14 (S5)
def test_other_delimiters_are_not_protected_current_behaviour(sep):
    v = "a" + sep + "=1"
    assert scraper.csv_safe(v) == v


def test_pipe_and_tab_are_cells_only_if_the_user_picks_them(tmp_path):
    raw = csv_text([job(title="a|=cmd", team="b\t=cmd")], tmp_path)
    assert dangerous_cells(raw) == []                    # in the file's own ; and , view: safe
    assert dangerous_cells(raw, seps="|\t") != []        # under a | or tab import: not protected


# ---------------------------------------------------------------- N3: NUL before a formula start
@pytest.mark.parametrize("field", ["title", "company", "location", "team", "salary", "backers",
                                   "matched", "posted", "source", "url"])
def test_job_strips_nul_from_every_text_field(field):
    assert getattr(job(**{field: "a\x00b\x00"}), field) == "ab"


def test_nul_led_formula_is_protected_in_the_written_file(tmp_path):
    row = csv_rows([job(title="\x00=1", team="a;\x00=1", company="\x00\x00@x")], tmp_path)[0]
    assert row["title"] == "'=1"
    assert row["team"] == "a;'=1"
    assert row["company"] == "'@x"
    assert "\x00" not in csv_text([job(title="\x00=1", url="https://x.test/\x00a")], tmp_path)


def test_nul_inside_a_text_does_not_hide_a_separator_formula(tmp_path):
    raw = csv_text([job(title="a;\x00=cmd", location="b,\x00 +1")], tmp_path)
    assert dangerous_cells(raw) == [] and "\x00" not in raw


def test_dangerous_cells_helper_ignores_nul_like_libreoffice():
    assert dangerous_cells("a;\x00=1\r\n") == ["\x00=1"]
