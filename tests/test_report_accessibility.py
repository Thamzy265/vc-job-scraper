"""M1-10: the generated report page meets basic accessibility (docs/ui/report-accessibility.md).

These tests read the generated HTML only. What the script does in a browser (sorting,
live count, empty row, aria-sort changes, focus staying put) is checked by QA.
"""
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import scraper  # noqa: E402

STATS = {"date": "2026-12-07", "matched": 2, "new": 1, "companies_ok": 1, "total": 5}


def job(title="Engineer", new=False, remote=False):
    return scraper.Job(company="Acme", title=title, location="London", url="https://x/1",
                       source="greenhouse", backers="VC", team="Eng", salary="", posted="2026-12-01",
                       matched="python", score=7, is_new=new, remote=remote)


def page_for(jobs, tmp_path):
    scraper.write_html(jobs, tmp_path / "r.html", STATS)
    return (tmp_path / "r.html").read_text(encoding="utf-8")


class Tree(HTMLParser):
    """Tiny element collector: list of (tag, attrs, text-inside, parent-chain)."""

    def __init__(self):
        super().__init__()
        self.stack, self.items = [], []

    def handle_starttag(self, tag, attrs):
        item = {"tag": tag, "attrs": dict(attrs), "text": "", "path": [s["tag"] for s in self.stack]}
        self.items.append(item)
        if tag not in ("input", "meta", "br", "link"):
            self.stack.append(item)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i]["tag"] == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        for s in self.stack:
            s["text"] += data

    def find(self, tag, **attrs):
        return [i for i in self.items if i["tag"] == tag and all(i["attrs"].get(k) == v for k, v in attrs.items())]


def tree(page):
    # only the markup, not the inline script
    t = Tree()
    t.feed(re.sub(r"<script>.*?</script>", "", page, flags=re.S))
    return t


def css(page):
    return re.search(r"<style>(.*?)</style>", page, re.S).group(1)


def script(page):
    return re.search(r"<script>(.*?)</script>", page, re.S).group(1)


# --- F1: column headers ----------------------------------------------------
SORTABLE = ["Score", "Role", "Company", "Location", "Salary", "Stack match", "Posted"]


def test_sortable_headers_hold_a_real_button_named_by_the_column(tmp_path):
    t = tree(page_for([job()], tmp_path))
    ths = [i for i in t.items if i["tag"] == "th"]
    assert len(ths) == 8
    buttons = [b for b in t.items if b["tag"] == "button" and "th" in b["path"]]
    assert [b["text"].strip() for b in buttons] == SORTABLE
    assert all(b["attrs"].get("type") == "button" for b in buttons)
    assert all(th["attrs"].get("scope") == "col" for th in ths)


def test_no_header_starts_with_aria_sort(tmp_path):
    t = tree(page_for([job()], tmp_path))
    assert not [i for i in t.items if "aria-sort" in i["attrs"]]


def test_script_sets_aria_sort_and_arrows_are_hidden_from_screen_readers(tmp_path):
    page = page_for([job()], tmp_path)
    js = script(page)
    assert "aria-sort" in js and "'ascending'" in js and "'descending'" in js
    assert "removeAttribute('aria-sort')" in js
    assert "▲" in js and "▼" in js
    t = tree(page)
    arrows = [i for i in t.items if i["tag"] == "span" and "arrow" in i["attrs"].get("class", "")]
    assert len(arrows) == 7 and all(a["attrs"].get("aria-hidden") == "true" for a in arrows)


def test_sorting_does_not_rebuild_the_header_so_focus_stays_on_the_button(tmp_path):
    js = script(page_for([job()], tmp_path))
    assert "innerHTML" not in js and "replaceChild" not in js
    assert ".focus" not in js   # nothing moves focus; the pressed button keeps it


# --- F2: names and labels --------------------------------------------------
def test_search_box_has_a_visible_label_tied_to_it(tmp_path):
    t = tree(page_for([job()], tmp_path))
    box = t.find("input", type="search")[0]
    labels = t.find("label", **{"for": box["attrs"]["id"]})
    assert len(labels) == 1 and labels[0]["text"].strip() == "Search roles"
    assert box["attrs"]["placeholder"] == "Keyword, company or location"


def test_first_header_reads_new_and_is_not_sortable(tmp_path):
    t = tree(page_for([job()], tmp_path))
    first = [i for i in t.items if i["tag"] == "th"][0]
    assert first["text"].strip() == "New"
    assert not [b for b in t.items if b["tag"] == "button" and b["text"].strip() == "New"]
    assert all(i["text"].strip() for i in t.items if i["tag"] == "th")


# --- F3: contrast and focus ------------------------------------------------
def _lum(hex_):
    rgb = [int(hex_[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def ratio(a, b):
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def _vars(block):
    return dict(re.findall(r"--(\w+):(#[0-9a-fA-F]{6})", block))


def test_ctl_variable_reaches_3_to_1_in_light_and_dark(tmp_path):
    c = css(page_for([job()], tmp_path))
    light = _vars(re.search(r":root\{([^}]*)\}", c).group(1))
    dark = _vars(re.search(r"prefers-color-scheme:dark\)\{:root\{([^}]*)\}", c).group(1))
    assert light["ctl"] == light["mut"] == "#78716c"
    assert dark["ctl"] == dark["mut"] == "#a8a29e"
    assert ratio(light["ctl"], light["bg"]) >= 3
    assert ratio(dark["ctl"], dark["bg"]) >= 3


def test_search_box_and_checkbox_edges_use_ctl(tmp_path):
    c = css(page_for([job()], tmp_path))
    assert re.search(r"input\[type=search\]\{[^}]*border:1px solid var\(--ctl\)", c)
    assert re.search(r"input\[type=checkbox\]\{[^}]*border:[^;}]*var\(--ctl\)", c)


def _rule(c, selector):
    m = re.search(rf"(?:^|[}}\n]){re.escape(selector)}\{{([^}}]*)\}}", c)
    return m.group(1) if m else None


def test_table_scroll_box_is_positioned_so_it_contains_the_screen_reader_only_text(tmp_path):
    # R1 (WCAG 1.4.10 Reflow): .sr is position:absolute; without a positioned ancestor its box
    # sits against the page, escapes the scroll box and makes the whole page scroll sideways.
    body = _rule(css(page_for([job()], tmp_path)), ".tw")
    assert body is not None
    assert "overflow-x:auto" in body and "position:relative" in body


def test_placeholder_uses_the_muted_colour_at_full_opacity_and_reaches_4_5_to_1(tmp_path):
    # R2 (WCAG 1.4.3): the browser default placeholder colour is below 4.5:1.
    c = css(page_for([job()], tmp_path))
    body = _rule(c, "input::placeholder")
    assert body is not None
    assert "color:var(--mut)" in body and "opacity:1" in body
    light = _vars(re.search(r":root\{([^}]*)\}", c).group(1))
    dark = _vars(re.search(r"prefers-color-scheme:dark\)\{:root\{([^}]*)\}", c).group(1))
    assert ratio(light["mut"], light["bg"]) >= 4.5
    assert ratio(dark["mut"], dark["bg"]) >= 4.5


def test_focus_outline_on_controls_buttons_and_links(tmp_path):
    c = css(page_for([job()], tmp_path))
    m = re.search(r"([^{}]*:focus-visible[^{}]*)\{([^}]*)\}", c)
    assert m and "outline:2px solid var(--acc)" in m.group(2) and "outline-offset:2px" in m.group(2)
    for sel in ("input", "button", "a", ".tw"):
        assert re.search(rf"(^|[,\s]){re.escape(sel)}:focus-visible", m.group(1)), sel


# --- count, empty state ----------------------------------------------------
def test_count_line_is_a_polite_live_region_and_correct_on_first_load(tmp_path):
    t = tree(page_for([job(), job("B")], tmp_path))
    count = t.find("p", id="count")[0]
    assert count["attrs"]["aria-live"] == "polite"
    assert count["text"].strip() == "Showing 2 of 2 roles"


def test_count_with_no_roles_says_zero_of_zero(tmp_path):
    t = tree(page_for([], tmp_path))
    assert t.find("p", id="count")[0]["text"].strip() == "Showing 0 of 0 roles"


def test_script_updates_the_count_after_filtering(tmp_path):
    js = script(page_for([job()], tmp_path))
    assert "'Showing '" in js and "' of '" in js and "' roles'" in js
    assert js.rstrip().count("f();") >= 1   # runs once on load too


def test_empty_row_is_full_width_hidden_and_outside_the_data_rows(tmp_path):
    page = page_for([job()], tmp_path)
    t = tree(page)
    cell = [i for i in t.items if i["tag"] == "td" and "No roles match" in i["text"]][0]
    assert cell["text"].strip() == "No roles match. Clear the search or untick the filters."
    assert cell["attrs"]["colspan"] == "8"
    row = [i for i in t.items if i["tag"] == "tr" and i["attrs"].get("id") == "empty"][0]
    assert "hidden" in row["attrs"]
    # data rows and sorting use the first tbody only; the empty row lives in its own
    assert len(t.find("tbody")) == 2
    assert "#data tr" in script(page) and "tBodies[0]" in script(page)


# --- structure -------------------------------------------------------------
def test_filters_region_table_name_and_page_basics(tmp_path):
    page = page_for([job()], tmp_path)
    t = tree(page)
    assert t.find("section", **{"aria-label": "Filters"})
    sec = t.find("section", **{"aria-label": "Filters"})[0]
    assert t.find("input", type="search")[0]["path"].count("section") == 1 and sec
    caption = t.find("caption")[0]
    assert caption["text"].strip() == "Roles"
    assert '<html lang="en">' in page and "<title>Startup job report — 2026-12-07</title>" in page
    assert len(t.find("h1")) == 1


def test_table_sits_in_its_own_named_focusable_scroll_container(tmp_path):
    page = page_for([job()], tmp_path)
    t = tree(page)
    box = t.find("div", **{"aria-label": "Roles table"})[0]
    assert box["attrs"]["role"] == "region" and box["attrs"]["tabindex"] == "0"
    assert t.find("table")[0]["path"][-1] == "div" and "div" in t.find("table")[0]["path"]
    assert re.search(r"\.tw\{[^}]*overflow-x:auto", css(page))
    # the page itself must not overflow at 320 px
    assert re.search(r"input\[type=search\]\{[^}]*max-width:100%", css(page))


def test_columns_hidden_below_700px_stay_hidden(tmp_path):
    assert "@media(max-width:699px){td:nth-child(7),th:nth-child(7),td:nth-child(8),th:nth-child(8){display:none}}" \
        in css(page_for([job()], tmp_path))


# --- links -----------------------------------------------------------------
def test_role_links_keep_new_tab_attrs_and_gain_a_screen_reader_suffix(tmp_path):
    page = page_for([job("Dev <b>")], tmp_path)
    t = tree(page)
    a = t.find("a")[0]
    assert a["attrs"]["target"] == "_blank" and a["attrs"]["rel"] == "noopener noreferrer"
    assert a["text"] == "Dev <b> (opens in a new tab)"
    assert '<span class="sr"> (opens in a new tab)</span>' in page
    assert "Dev &lt;b&gt;" in page
    assert re.search(r"\.sr\{[^}]*position:absolute", css(page))


# --- C3: Posted sort -------------------------------------------------------
def test_sort_compares_as_a_number_only_when_the_whole_cell_is_a_number(tmp_path):
    js = script(page_for([job()], tmp_path))
    assert "parseFloat" not in js
    assert "const NUM=/^-?\\d+(\\.\\d+)?$/;" in js
    assert "const nx=NUM.test(x),ny=NUM.test(y);" in js   # numeric cells sort before text cells
    assert "localeCompare" in js


# --- unchanged -------------------------------------------------------------
def test_page_stays_self_contained_with_one_script(tmp_path):
    page = page_for([job()], tmp_path)
    assert page.count("<script>") == 1 and "<script src" not in page
    assert "<link" not in page and "@import" not in page and "url(" not in page


# --- follow-up: zero jobs without JavaScript, and a consistent mixed-column sort ----
def test_empty_row_is_visible_in_the_static_html_when_there_are_no_jobs(tmp_path):
    t = tree(page_for([], tmp_path))
    row = [i for i in t.items if i["tag"] == "tr" and i["attrs"].get("id") == "empty"][0]
    assert "hidden" not in row["attrs"]


def test_mixed_column_sort_is_a_total_order_under_node(tmp_path):
    import pytest
    from test_report_accessibility_edges import NODE, click, col, run_page, mk
    if NODE is None:
        pytest.skip("node is not installed")
    cells = ["9", "10", "1a", "", "b", "2", "-1"]
    want_asc = ["-1", "2", "9", "10", "", "1a", "b"]   # numbers first, then text by localeCompare
    for order in (cells, cells[::-1], cells[3:] + cells[:3]):
        jobs = [mk(f"j{i}", salary=c) for i, c in enumerate(order)]
        _, asc = run_page(page_for(jobs, tmp_path), [click("Salary")], tmp_path)
        desc = run_page(page_for(jobs, tmp_path), [click("Salary"), click("Salary")], tmp_path)[-1]
        assert col(asc, 5) == want_asc
        assert col(desc, 5) == want_asc[::-1]


def test_stack_match_and_posted_columns_hide_at_699px_and_show_at_700px(tmp_path):
    # Q1: the spec says hidden below 700 px, shown at 700 px and wider.
    c = css(page_for([job()], tmp_path))
    (limit,) = re.findall(r"@media\(max-width:(\d+)px\)\{td:nth-child\(7\)", c)
    assert int(limit) >= 699      # applies at 699
    assert not int(limit) >= 700  # does not apply at 700


def test_search_box_is_wide_enough_for_the_placeholder_and_still_fits_a_320px_screen(tmp_path):
    # Q3: at 220 px the approved placeholder was clipped. max-width:100% keeps 320 px from scrolling.
    body = _rule(css(page_for([job()], tmp_path)), "input[type=search]")
    m = re.search(r"min-width:(\d+)px", body)
    assert m and 260 <= int(m.group(1)) <= 280
    assert "max-width:100%" in body and "box-sizing:border-box" in body
    assert "Keyword, company or location" in page_for([job()], tmp_path)
