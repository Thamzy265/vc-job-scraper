"""M1-10 (tester): edge cases and behaviour for the report page, written independently of
tests/test_report_accessibility.py.

Three layers:
  1. Hostile / odd job data through write_html, checked with a real HTML parser.
  2. Static structure and CSS (ids, labels, names, contrast computed from the page's own variables).
  3. The page's inline script executed by `node` against a tiny hand-written DOM stub built from
     the generated markup (sorting, aria-sort, arrows, search, count, empty row, focus).
     Skipped with a reason when `node` is not installed. No browser, no packages, no network.
"""
import json
import re
import shutil
import subprocess
import sys
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import scraper  # noqa: E402

STATS = {"date": "2026-12-07", "matched": 0, "new": 0, "companies_ok": 1, "total": 1}
SUFFIX = " (opens in a new tab)"
VOID = {"input", "meta", "br", "link", "img", "hr"}


def mk(title="Engineer", company="Acme", location="London", url="https://x/1", backers="", team="",
       salary="", posted="2026-12-01", matched="python", score=5, new=False, remote=False):
    return scraper.Job(company=company, title=title, location=location, url=url, source="greenhouse",
                       backers=backers, team=team, salary=salary, posted=posted, matched=matched,
                       score=score, is_new=new, remote=remote)


def page_for(jobs, tmp_path):
    scraper.write_html(jobs, tmp_path / "r.html", STATS)
    return (tmp_path / "r.html").read_bytes().decode("utf-8")   # bytes: keep \r\n as written


# --- a small, real-parser DOM -------------------------------------------------
class Node:
    def __init__(self, tag, attrs, parent):
        self.tag, self.attrs, self.parent, self.kids = tag, attrs, parent, []

    def walk(self):
        yield self
        for k in self.kids:
            if isinstance(k, Node):
                yield from k.walk()

    def text(self):
        return "".join(k if isinstance(k, str) else k.text() for k in self.kids)

    def to_json(self):
        kids = [{"t": k} if isinstance(k, str) else k.to_json() for k in self.kids]
        return {"tag": self.tag, "attrs": self.attrs, "kids": kids}


class Builder(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("#root", {}, None)
        self.cur = self.root

    def handle_starttag(self, tag, attrs):
        n = Node(tag, {k: ("" if v is None else v) for k, v in attrs}, self.cur)
        self.cur.kids.append(n)
        if tag not in VOID:
            self.cur = n

    def handle_endtag(self, tag):
        c = self.cur
        while c is not None and c.tag != tag:
            c = c.parent
        if c is not None and c.parent is not None:
            self.cur = c.parent

    def handle_data(self, data):
        if self.cur.kids and isinstance(self.cur.kids[-1], str):
            self.cur.kids[-1] += data
        else:
            self.cur.kids.append(data)


def split_script(page):
    m = re.search(r"<script>(.*?)</script>", page, re.S)
    return re.sub(r"<script>.*?</script>", "", page, flags=re.S), (m.group(1) if m else "")


def dom(page):
    markup, _ = split_script(page)
    b = Builder()
    b.feed(markup)
    return b.root


def els(root, tag):
    return [n for n in root.walk() if n.tag == tag]


def data_rows(root):
    tb = els(root, "tbody")[0]
    return [k for k in tb.kids if isinstance(k, Node) and k.tag == "tr"]


def css(page):
    return re.search(r"<style>(.*?)</style>", page, re.S).group(1)


# --- 1. hostile and odd data --------------------------------------------------
HOSTILE = [
    "<script>alert(1)</script>",
    "</td></tr></tbody></table><tr id=empty hidden><td>x</td></tr>",
    '"><img src=x onerror=alert(1)>',
    "&amp; &lt;b&gt; &#x41; ' \" &",
    "{x} {{y}} ${1+1} `tick` %s %(a)s \\n",
    "line1\nline2\r\n</tbody><tbody>",
    "A" * 20000,
    "مرحبا بالعالم \u202e rtl \u200f",
    "emoji \U0001F600\U0001F680 café ß",
    "(opens in a new tab)",
    "No roles match. Clear the search or untick the filters.",
    "Showing 0 of 0 roles",
    "</script><script>alert(2)</script>",
]


def _baseline_counts(tmp_path_factory):
    d = tmp_path_factory.mktemp("base")
    return Counter(n.tag for n in dom(page_for([mk("benign")], d)).walk())


@pytest.mark.parametrize("bad", HOSTILE, ids=[f"h{i}" for i in range(len(HOSTILE))])
def test_hostile_text_in_every_field_stays_text_and_never_changes_the_markup(bad, tmp_path, tmp_path_factory):
    job = mk(title=bad, company=bad, location=bad, salary=bad, team=bad, backers=bad, matched=bad,
             posted=bad, url="https://x/?a=1&b=" + bad)
    page = page_for([job], tmp_path)
    markup, js = split_script(page)
    # still exactly one script, with none of the job text in it
    assert page.count("<script") == 1 and page.count("</script>") == 1
    assert bad[:30] not in js or len(bad) < 3
    root = dom(page)
    assert Counter(n.tag for n in root.walk()) == _baseline_counts(tmp_path_factory)
    assert len(els(root, "tbody")) == 2 and len(els(root, "table")) == 1
    assert len([n for n in root.walk() if n.attrs.get("id") == "empty"]) == 1
    assert len([n for n in root.walk() if n.attrs.get("id") == "count"]) == 1
    (row,) = data_rows(root)
    cells = [k for k in row.kids if isinstance(k, Node) and k.tag == "td"]
    assert len(cells) == 8
    assert cells[2].text() == bad + SUFFIX + bad          # title + hidden suffix + team
    assert cells[3].text() == bad + bad                   # company + backers
    assert cells[4].text() == bad                         # location
    assert cells[5].text() == bad and cells[6].text() == bad and cells[7].text() == bad
    (a,) = els(row, "a")
    assert a.attrs["href"] == "https://x/?a=1&b=" + bad   # attribute value round-trips, no break-out
    assert set(a.attrs) == {"href", "target", "rel"}
    assert els(root, "p")[-1] is not None
    count = [n for n in root.walk() if n.attrs.get("id") == "count"][0]
    assert count.text() == "Showing 1 of 1 roles"


def test_text_that_looks_like_page_copy_does_not_fake_the_count_or_empty_row(tmp_path):
    jobs = [mk("Showing 0 of 0 roles"), mk("No roles match. Clear the search or untick the filters.")]
    root = dom(page_for(jobs, tmp_path))
    assert [n for n in root.walk() if n.attrs.get("id") == "count"][0].text() == "Showing 2 of 2 roles"
    empties = [n for n in root.walk() if n.attrs.get("id") == "empty"]
    assert len(empties) == 1 and "hidden" in empties[0].attrs
    assert empties[0].parent is els(root, "tbody")[1]


def test_job_with_every_optional_field_empty_still_has_eight_well_formed_cells(tmp_path):
    root = dom(page_for([mk("T", company="", location="", salary="", team="", backers="", matched="",
                            posted="", score=0)], tmp_path))
    (row,) = data_rows(root)
    assert len([k for k in row.kids if isinstance(k, Node) and k.tag == "td"]) == 8
    assert len(els(root, "tbody")) == 2


@pytest.mark.parametrize("url", ["", "ftp://x/y", "javascript:alert(1)", "//x/y", "x y"])
def test_missing_or_odd_url_keeps_the_page_well_formed(url, tmp_path):
    # Whether such a link should be a link at all is M1-5; here only the page structure is checked.
    root = dom(page_for([mk("Title", url=url)], tmp_path))
    (row,) = data_rows(root)
    assert len([k for k in row.kids if isinstance(k, Node) and k.tag == "td"]) == 8
    assert len(els(root, "a")) <= 1
    for a in els(root, "a"):
        assert a.text() == "Title" + SUFFIX   # suffix lives inside the link, never loose beside it
    assert len(els(root, "table")) == 1 and len(els(root, "tbody")) == 2


def test_one_hundred_rows_count_and_structure(tmp_path):
    root = dom(page_for([mk(f"T{i}", score=i) for i in range(100)], tmp_path))
    assert len(data_rows(root)) == 100
    assert [n for n in root.walk() if n.attrs.get("id") == "count"][0].text() == "Showing 100 of 100 roles"
    assert len([n for n in root.walk() if n.attrs.get("id") == "empty"]) == 1


# --- 2. structure -------------------------------------------------------------
def _sample_page(tmp_path):
    return page_for([mk("A", new=True, remote=True, team="Eng", backers="VC"), mk("B"),
                     mk("C <x>", location="Remote - EU", remote=True)], tmp_path)


def test_empty_report_is_valid_and_says_zero_of_zero(tmp_path):
    page = page_for([], tmp_path)
    root = dom(page)
    assert page.startswith("<!DOCTYPE html>") and page.count("<script") == 1
    assert [n for n in root.walk() if n.attrs.get("id") == "count"][0].text() == "Showing 0 of 0 roles"
    assert len(els(root, "th")) == 8 and len(els(root, "tbody")) == 2 and not data_rows(root)
    (empty,) = [n for n in root.walk() if n.attrs.get("id") == "empty"]
    assert empty.kids[0].attrs["colspan"] == "8"
    assert empty.kids[0].text() == "No roles match. Clear the search or untick the filters."


def test_landmark_and_uniqueness_counts(tmp_path):
    page = _sample_page(tmp_path)
    root = dom(page)
    for tag, n in (("h1", 1), ("table", 1), ("caption", 1), ("tbody", 2), ("thead", 1), ("section", 1),
                   ("title", 1)):
        assert len(els(root, tag)) == n, tag
    assert page.count("<script") == 1
    assert len([n for n in root.walk() if "aria-live" in n.attrs]) == 1
    ids = [n.attrs["id"] for n in root.walk() if "id" in n.attrs]
    assert len(ids) == len(set(ids))
    assert len(els(root, "th")) == 8
    for row in data_rows(root):
        assert len([k for k in row.kids if isinstance(k, Node) and k.tag == "td"]) == 8
    assert 'lang="en"' in page.split(">", 2)[1] + ">"


def test_every_for_matches_an_id_and_every_control_has_a_name(tmp_path):
    root = dom(_sample_page(tmp_path))
    ids = {n.attrs["id"] for n in root.walk() if "id" in n.attrs}
    labels = els(root, "label")
    for lab in labels:
        if "for" in lab.attrs:
            assert lab.attrs["for"] in ids
    for b in els(root, "button"):
        own = "".join(k for k in b.kids if isinstance(k, str)).strip()
        assert own and b.attrs.get("type") == "button"
    named_by_label = {lab.attrs["for"] for lab in labels if "for" in lab.attrs and lab.text().strip()}
    for inp in els(root, "input"):
        wrapped = []
        p = inp.parent
        while p is not None:
            if p.tag == "label" and p.text().strip():
                wrapped.append(p)
            p = p.parent
        assert wrapped or inp.attrs.get("id") in named_by_label or inp.attrs.get("aria-label"), inp.attrs
    for a in els(root, "a"):
        assert a.text().strip()


def test_no_positive_tabindex_no_static_aria_sort_and_aria_hidden_never_on_focusable(tmp_path):
    root = dom(_sample_page(tmp_path))
    for n in root.walk():
        if "tabindex" in n.attrs:
            assert int(n.attrs["tabindex"]) <= 0
        assert "aria-sort" not in n.attrs
        if n.attrs.get("aria-hidden") == "true":
            inside = [m for m in n.walk() if m.tag in ("a", "button", "input", "select", "textarea")
                      or "tabindex" in m.attrs]
            assert not inside
    assert [n.attrs["tabindex"] for n in root.walk() if "tabindex" in n.attrs] == ["0"]   # only the scroll box


def test_each_header_cell_is_scope_col_and_only_the_arrow_is_aria_hidden(tmp_path):
    root = dom(_sample_page(tmp_path))
    hidden = [n for n in root.walk() if "aria-hidden" in n.attrs]
    assert len(hidden) == 7 and all(n.tag == "span" and n.text() == "" for n in hidden)  # arrows start blank
    assert all(th.attrs.get("scope") == "col" for th in els(root, "th"))


def test_checkboxes_have_visible_text_labels_and_search_label_precedes_the_box(tmp_path):
    root = dom(_sample_page(tmp_path))
    texts = sorted(lab.text().strip() for lab in els(root, "label"))
    assert texts == ["New only", "Remote only", "Search roles"]
    sec = els(root, "section")[0]
    tags = [n.tag for n in sec.walk() if n.tag in ("label", "input")]
    assert tags[:2] == ["label", "input"]   # label before the box in reading order


# --- 3. CSS -------------------------------------------------------------------
def _lum(h):
    c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def ratio(a, b):
    hi, lo = sorted((_lum(a), _lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def schemes(page):
    c = css(page)
    light = dict(re.findall(r"--(\w+):(#[0-9a-fA-F]{6})", re.search(r":root\{([^}]*)\}", c).group(1)))
    dark = dict(re.findall(r"--(\w+):(#[0-9a-fA-F]{6})",
                           re.search(r"prefers-color-scheme:dark\)\{:root\{([^}]*)\}", c).group(1)))
    return {"light": light, "dark": dark}


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_colour_contrast_of_text_controls_and_accent_in_both_schemes(scheme, tmp_path):
    p = schemes(page_for([mk()], tmp_path))[scheme]
    assert {"bg", "fg", "mut", "ctl", "acc", "new", "line"} <= set(p)
    assert ratio(p["ctl"], p["bg"]) >= 3          # search border, checkbox edge
    assert ratio(p["acc"], p["bg"]) >= 4.5        # links, and the focus outline (needs 3)
    assert ratio(p["fg"], p["bg"]) >= 4.5
    assert ratio(p["mut"], p["bg"]) >= 4.5        # secondary text, headers
    assert ratio(p["mut"], p["new"]) >= 4.5       # secondary text on the tinted NEW row
    assert ratio(p["fg"], p["new"]) >= 4.5 and ratio(p["acc"], p["new"]) >= 4.5
    assert ratio(p["bg"], p["acc"]) >= 4.5        # NEW badge text and the checkbox tick on the accent fill


def test_ctl_is_defined_in_both_schemes_and_is_the_only_colour_for_control_edges(tmp_path):
    page = page_for([mk()], tmp_path)
    s = schemes(page)
    assert "ctl" in s["light"] and "ctl" in s["dark"]
    c = css(page)
    # unchecked checkbox and search edges use --ctl; they do not use the faint --line
    for rule in re.findall(r"input\[type=(?:search|checkbox)\]\{[^}]*\}", c):
        assert "var(--line)" not in rule


def test_no_hard_coded_colours_outside_the_variable_definitions(tmp_path):
    c = css(page_for([mk()], tmp_path))
    stripped = re.sub(r":root\{[^}]*\}", "", c)
    assert not re.findall(r"#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(", stripped)
    assert not re.search(r"\b(white|black|red|blue|green|gray|grey)\b\s*[;}]", stripped)


def test_nothing_removes_the_focus_outline(tmp_path):
    c = css(page_for([mk()], tmp_path))
    assert not re.search(r"outline\s*:\s*(none|0)\b", c)
    assert not re.search(r"outline-width\s*:\s*0", c)
    assert not re.search(r":focus\s*\{[^}]*outline", c) or "focus-visible" in c


def test_checked_state_has_a_tick_shape_not_only_a_colour_change(tmp_path):
    c = css(page_for([mk()], tmp_path))
    m = re.search(r"input\[type=checkbox\]:checked::after\{([^}]*)\}", c)
    assert m and 'content:""' in m.group(1) and "border-width:0 2px 2px 0" in m.group(1)
    assert "rotate(45deg)" in m.group(1)


def test_targets_and_reflow_rules_for_320px(tmp_path):
    c = css(page_for([mk()], tmp_path))
    assert re.search(r"\.controls label\{[^}]*min-height:24px", c)
    assert re.search(r"th button\{[^}]*min-height:24px", c)
    assert re.search(r"\.controls\{[^}]*flex-wrap:wrap", c)
    for w in re.findall(r"min-width:(\d+)px", c):
        assert int(w) <= 272                      # 320 minus the 24px body padding each side
    assert not re.search(r"(?<!min-)(?<!max-)width:\d{3,}px", c)
    assert not re.search(r"body\{[^}]*(min-width|overflow-x:\s*scroll)", c)
    assert re.search(r"\.tw\{[^}]*overflow-x:auto", c)


def test_columns_seven_and_eight_are_hidden_only_by_the_below_700px_rule(tmp_path):
    c = css(page_for([mk()], tmp_path))
    assert len(re.findall(r"display:none", c)) == 1
    assert len(re.findall(r"@media\(max-width:699px\)", c)) == 1
    for n in ("7", "8"):
        assert f"td:nth-child({n})" in c and f"th:nth-child({n})" in c


# --- 4. script behaviour under node ------------------------------------------
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed; script behaviour is checked by QA in a browser")

HARNESS = r"""
const fs = require('fs');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
class Txt { constructor(t){ this.text=t; this.parent=null; } get textContent(){ return this.text; } }
class El {
  constructor(tag, attrs){ this.tag=tag; this.attrs=attrs||{}; this.children=[]; this.parent=null; this.style={};
    this.listeners={}; this.focusCalls=0; this.checked=false; this.value=''; }
  get id(){ return this.attrs.id; }
  get parentElement(){ return this.parent; }
  get firstChild(){ return this.children[0]; }
  get classList(){ const s=(this.attrs['class']||'').split(/\s+/); return { contains: c => s.includes(c) }; }
  get dataset(){ const o={}; for (const k in this.attrs) if (k.startsWith('data-')) o[k.slice(5).replace(/-(\w)/g,(m,c)=>c.toUpperCase())]=this.attrs[k]; return o; }
  get hidden(){ return 'hidden' in this.attrs; }
  set hidden(v){ if (v) this.attrs.hidden=''; else delete this.attrs.hidden; }
  get textContent(){ return this.children.map(c=>c.textContent).join(''); }
  set textContent(v){ this.writes=(this.writes||0)+1; this.children=[]; const t=new Txt(String(v)); t.parent=this; this.children.push(t); }
  get cells(){ return this.children.filter(c=>c.tag==='td'||c.tag==='th'); }
  get cellIndex(){ return this.parent.cells.indexOf(this); }
  get tBodies(){ return this.children.filter(c=>c.tag==='tbody'); }
  getAttribute(n){ return n in this.attrs ? this.attrs[n] : null; }
  setAttribute(n,v){ this.attrs[n]=String(v); }
  removeAttribute(n){ delete this.attrs[n]; }
  addEventListener(t,f){ (this.listeners[t]=this.listeners[t]||[]).push(f); }
  focus(){ this.focusCalls++; }
  remove(){ if (this.parent){ this.parent.children=this.parent.children.filter(c=>c!==this); this.parent=null; } }
  appendChild(c){ if (c.parent) c.parent.children=c.parent.children.filter(x=>x!==c); c.parent=this; this.children.push(c); return c; }
  cloneNode(){ const c=new El(this.tag, JSON.parse(JSON.stringify(this.attrs))); for (const k of this.children){
      const kk = k instanceof Txt ? new Txt(k.text) : k.cloneNode(true); kk.parent=c; c.children.push(kk); } return c; }
  descendants(){ const out=[]; const go=n=>{ for (const k of n.children){ if (k instanceof El){ out.push(k); go(k);} } }; go(this); return out; }
  static matches(el, part){ const m=/^([a-z0-9]*)((?:[.#][\w-]+)*)$/i.exec(part); if(!m) throw new Error('selector '+part);
    if (m[1] && el.tag!==m[1]) return false;
    for (const x of (m[2].match(/[.#][\w-]+/g)||[])){ if (x[0]==='.' && !el.classList.contains(x.slice(1))) return false;
      if (x[0]==='#' && el.attrs.id!==x.slice(1)) return false; } return true; }
  querySelectorAll(sel){ const parts=sel.trim().split(/\s+/); const root=this;
    return this.descendants().filter(el=>{ if(!El.matches(el, parts[parts.length-1])) return false;
      let i=parts.length-2, p=el.parent; while(i>=0 && p && p!==root.parent){ if(El.matches(p, parts[i])) i--; p=p.parent; } return i<0; }); }
  querySelector(sel){ return this.querySelectorAll(sel)[0]||null; }
}
function build(n, parent){ if (n.t!==undefined){ const t=new Txt(n.t); t.parent=parent; parent.children.push(t); return; }
  const e=new El(n.tag, n.attrs); e.parent=parent; parent.children.push(e); n.kids.forEach(k=>build(k,e)); }
const document = new El('#document', {});
input.tree.kids.forEach(k=>build(k, document));
document.getElementById = id => document.descendants().find(e=>e.attrs.id===id)||null;
const fire=(el,t)=>(el.listeners[t]||[]).forEach(f=>f({target:el, type:t}));
new Function('document','window', input.script)(document, {});
const ths = () => document.querySelectorAll('th');
function snap(){
  const empty=document.getElementById('empty'), tb=document.getElementById('t').tBodies;
  return { count: document.getElementById('count').textContent,
    countWrites: document.getElementById('count').writes||0,
    emptyHidden: empty.hidden, emptyInSecondTbody: empty.parent===tb[1], secondTbodyKids: tb[1].children.length,
    rows: tb[0].children.map(tr=>({cells: tr.cells.map(c=>c.textContent), shown: tr.style.display!=='none'})),
    aria: ths().map(th=>th.getAttribute('aria-sort')),
    arrows: ths().map(th=>{ const a=th.querySelector('.arrow'); return a?a.textContent:null; }),
    focus: document.descendants().reduce((s,e)=>s+e.focusCalls,0) };
}
const out=[snap()];
for (const s of input.steps){
  if (s.op==='type'){ const q=document.getElementById('q'); q.value=s.value; fire(q,'input'); }
  else if (s.op==='check'){ const c=document.getElementById(s.id); c.checked=s.value; fire(c,'input'); }
  else if (s.op==='click'){ const b=document.querySelectorAll('th button').find(b=>b.children.filter(c=>c instanceof Txt).map(c=>c.text).join('')===s.header);
    if(!b) throw new Error('no header button named '+s.header); fire(b,'click'); }
  out.push(snap());
}
console.log(JSON.stringify(out));
"""


def run_page(page, steps=(), tmp_path=None):
    root = dom(page)
    _, js = split_script(page)
    payload = json.dumps({"tree": root.to_json(), "script": js, "steps": list(steps)})
    harness = tmp_path / "harness.js"
    harness.write_text(HARNESS, encoding="utf-8")
    p = subprocess.run([NODE, str(harness)], input=payload, capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


def titles(snapshot, only_shown=False):
    out = []
    for r in snapshot["rows"]:
        if only_shown and not r["shown"]:
            continue
        out.append(r["cells"][2].replace(SUFFIX, ""))
    return out


def col(snapshot, i):
    return [r["cells"][i] for r in snapshot["rows"]]


def click(h):
    return {"op": "click", "header": h}


FIXTURE = [
    mk("Backend Engineer", "Acme", "London", salary="£50k", score=7, new=True, posted="2026-12-01"),
    mk("Frontend Engineer", "Beta", "Remote - EU", score=10, remote=True, posted="2025-01-15"),
    mk("Data Scientist", "Acme", "Berlin", score=2, new=True, remote=True, posted="2026-02-03"),
    mk("Designer", "Gamma", "Paris", score=9, posted=""),
]
TH_INDEX = {"Score": 1, "Role": 2, "Company": 3, "Location": 4, "Salary": 5, "Stack match": 6, "Posted": 7}


@needs_node
def test_first_load_state_count_empty_row_aria_and_focus(tmp_path):
    (s,) = run_page(page_for(FIXTURE, tmp_path), tmp_path=tmp_path)
    assert s["count"] == "Showing 4 of 4 roles" and s["emptyHidden"] is True
    assert titles(s) == ["Backend Engineer", "Frontend Engineer", "Data Scientist", "Designer"]
    assert all(a is None for a in s["aria"]) and set(s["arrows"]) <= {"", None} and s["focus"] == 0
    assert s["emptyInSecondTbody"] and s["secondTbodyKids"] == 1


@needs_node
def test_score_sorts_numerically_ascending_then_descending(tmp_path):
    jobs = [mk("two", score=2), mk("ten", score=10), mk("nine", score=9), mk("neg", score=-3), mk("zero", score=0)]
    _, asc, desc = run_page(page_for(jobs, tmp_path), [click("Score"), click("Score")], tmp_path)
    assert col(asc, 1) == ["-3", "0", "2", "9", "10"]
    assert col(desc, 1) == ["10", "9", "2", "0", "-3"]


@needs_node
def test_posted_sorts_by_date_across_months_and_years_with_empty_cells(tmp_path):
    dates = ["2026-01-15", "2025-12-31", "", "2026-02-03", "2024-07-09", "2026-01-02"]
    jobs = [mk(f"j{i}", posted=d) for i, d in enumerate(dates)]
    _, asc, desc = run_page(page_for(jobs, tmp_path), [click("Posted"), click("Posted")], tmp_path)
    expected = ["", "2024-07-09", "2025-12-31", "2026-01-02", "2026-01-15", "2026-02-03"]
    assert col(asc, 7) == expected
    assert col(desc, 7) == expected[::-1]


@needs_node
def test_company_sort_ignores_case_and_places_accents_with_their_letter(tmp_path):
    names = ["banana", "Apple", "Zebra", "Éclair", "cherry", "dates"]
    jobs = [mk(f"j{i}", company=n) for i, n in enumerate(names)]
    _, asc, desc = run_page(page_for(jobs, tmp_path), [click("Company"), click("Company")], tmp_path)
    expected = ["Apple", "banana", "cherry", "dates", "Éclair", "Zebra"]
    assert col(asc, 3) == expected and col(desc, 3) == expected[::-1]


@needs_node
def test_negative_and_decimal_numbers_sort_as_numbers_and_text_cells_as_text(tmp_path):
    nums = [mk(f"n{i}", salary=s) for i, s in enumerate(["1.5", "10", "-2", "2.25", "9"])]
    _, asc = run_page(page_for(nums, tmp_path), [click("Salary")], tmp_path)
    assert col(asc, 5) == ["-2", "1.5", "2.25", "9", "10"]
    mixed = [mk(f"m{i}", salary=s) for i, s in enumerate(["n/a", "9", "10"])]
    _, asc = run_page(page_for(mixed, tmp_path), [click("Salary")], tmp_path)
    assert col(asc, 5) == ["9", "10", "n/a"]   # pairwise rule: 9 vs 10 numeric, "n/a" vs anything as text
    notnum = [mk(f"p{i}", salary=s) for i, s in enumerate(["1e3", "+5", "5.", ".5", "0x10", "2"])]
    _, asc = run_page(page_for(notnum, tmp_path), [click("Salary")], tmp_path)
    assert sorted(col(asc, 5)) == sorted(["1e3", "+5", "5.", ".5", "0x10", "2"])   # nothing lost or duplicated


@needs_node
def test_year_only_cell_is_numeric_and_sorts_before_full_dates_which_stay_text(tmp_path):
    jobs = [mk("a", posted="2026-12-01"), mk("b", posted="2026"), mk("c", posted="2025-06-30")]
    _, asc = run_page(page_for(jobs, tmp_path), [click("Posted")], tmp_path)
    assert col(asc, 7) == ["2026", "2025-06-30", "2026-12-01"]   # a year-only cell is a number: numbers sort before text


@needs_node
def test_aria_sort_and_arrow_are_on_exactly_the_pressed_header_and_focus_is_never_moved(tmp_path):
    steps = [click("Score"), click("Score"), click("Company"), click("Posted"), click("Posted"), click("Posted")]
    snaps = run_page(page_for(FIXTURE, tmp_path), steps, tmp_path)
    expect = [("Score", "ascending"), ("Score", "descending"), ("Company", "ascending"),
              ("Posted", "ascending"), ("Posted", "descending"), ("Posted", "ascending")]
    for s, (name, direction) in zip(snaps[1:], expect):
        i = TH_INDEX[name]
        assert [k for k, v in enumerate(s["aria"]) if v] == [i]
        assert s["aria"][i] == direction
        arrows = [k for k, v in enumerate(s["arrows"]) if v]
        assert arrows == [i] and s["arrows"][i] == ("▲" if direction == "ascending" else "▼")
        assert s["aria"][0] is None and s["focus"] == 0     # the "New" header never gets a sort state


@needs_node
def test_sorting_never_touches_or_counts_the_empty_row_and_keeps_every_row(tmp_path):
    steps = [click(h) for h in TH_INDEX] + [click("Score"), click("Score")]
    snaps = run_page(page_for(FIXTURE, tmp_path), steps, tmp_path)
    for s in snaps:
        assert len(s["rows"]) == 4 and sorted(titles(s)) == sorted(titles(snaps[0]))
        assert s["emptyInSecondTbody"] and s["secondTbodyKids"] == 1
        assert s["count"] == "Showing 4 of 4 roles" and s["emptyHidden"] is True


@needs_node
def test_sorting_keeps_the_current_filter_and_count(tmp_path):
    steps = [{"op": "type", "value": "acme"}, click("Score"), click("Score")]
    _, _, asc, desc = run_page(page_for(FIXTURE, tmp_path), steps, tmp_path)
    assert titles(asc, only_shown=True) == ["Data Scientist", "Backend Engineer"]
    assert titles(desc, only_shown=True) == ["Backend Engineer", "Data Scientist"]
    assert asc["count"] == desc["count"] == "Showing 2 of 4 roles"


@needs_node
def test_filters_combined_update_the_count_and_toggle_the_empty_row(tmp_path):
    steps = [
        {"op": "type", "value": "acme"},
        {"op": "check", "id": "newOnly", "value": True},
        {"op": "check", "id": "remoteOnly", "value": True},
        {"op": "type", "value": "zzz"},
        {"op": "type", "value": ""},
        {"op": "check", "id": "newOnly", "value": False},
        {"op": "check", "id": "remoteOnly", "value": False},
        {"op": "type", "value": "ACME"},
    ]
    everyone = ["Backend Engineer", "Frontend Engineer", "Data Scientist", "Designer"]
    want = [
        (["Backend Engineer", "Data Scientist"], True),
        (["Backend Engineer", "Data Scientist"], True),
        (["Data Scientist"], True),
        ([], False),
        (["Data Scientist"], True),                         # new + remote, no search
        (["Frontend Engineer", "Data Scientist"], True),    # remote only
        (everyone, True),
        (["Backend Engineer", "Data Scientist"], True),     # case-insensitive search
    ]
    snaps = run_page(page_for(FIXTURE, tmp_path), steps, tmp_path)[1:]
    assert len(snaps) == len(want)
    for snap, (shown, empty_hidden) in zip(snaps, want):
        assert sorted(titles(snap, True)) == sorted(shown)
        assert snap["count"] == f"Showing {len(shown)} of 4 roles"
        assert snap["emptyHidden"] is empty_hidden


@needs_node
@pytest.mark.parametrize("term", ["tab", "opens", "no roles", "roles table", "showing", "clear the search", "filters"])
def test_search_never_matches_through_hidden_text_or_the_empty_row(term, tmp_path):
    _, s = run_page(page_for(FIXTURE, tmp_path), [{"op": "type", "value": term}], tmp_path)
    assert titles(s, True) == [] and s["count"] == "Showing 0 of 4 roles"
    assert s["emptyHidden"] is False and s["emptyInSecondTbody"]


@needs_node
def test_search_new_matches_only_rows_that_show_the_new_badge(tmp_path):
    # Regression lock: the visible NEW badge text has always been searchable. Only new rows carry it.
    _, s = run_page(page_for(FIXTURE, tmp_path), [{"op": "type", "value": "new"}], tmp_path)
    assert sorted(titles(s, True)) == ["Backend Engineer", "Data Scientist"]
    assert s["count"] == "Showing 2 of 4 roles"


@needs_node
def test_literal_screen_reader_text_in_a_job_title_is_searchable_but_the_real_suffix_is_not(tmp_path):
    jobs = [mk("Plain role"), mk("(opens in a new tab)"), mk("No roles match. Clear it"), mk("Showing 0 of 0 roles")]
    base = page_for(jobs, tmp_path)
    _, a, b, c, d = run_page(base, [{"op": "type", "value": v} for v in
                                    ("opens in a new tab", "no roles match", "showing 0 of 0", "plain")], tmp_path)
    assert titles(a, True) == ["(opens in a new tab)"] and a["count"] == "Showing 1 of 4 roles"
    assert titles(b, True) == ["No roles match. Clear it"] and b["emptyHidden"] is True
    assert titles(c, True) == ["Showing 0 of 0 roles"] and c["count"] == "Showing 1 of 4 roles"
    assert titles(d, True) == ["Plain role"]


@needs_node
def test_zero_jobs_script_runs_shows_the_empty_row_and_sorting_is_harmless(tmp_path):
    first, after = run_page(page_for([], tmp_path), [click("Score")], tmp_path)
    assert first["count"] == "Showing 0 of 0 roles" and first["emptyHidden"] is False
    assert after["aria"][1] == "ascending" and after["rows"] == [] and after["emptyHidden"] is False


@needs_node
def test_single_job_sorts_and_filters(tmp_path):
    steps = [click("Role"), click("Role"), {"op": "type", "value": "nomatch"}, {"op": "type", "value": ""}]
    s = run_page(page_for([mk("Only")], tmp_path), steps, tmp_path)
    assert s[2]["aria"][2] == "descending"
    assert s[3]["count"] == "Showing 0 of 1 roles" and s[3]["emptyHidden"] is False
    assert s[4]["count"] == "Showing 1 of 1 roles" and s[4]["emptyHidden"] is True


@needs_node
def test_hostile_titles_do_not_break_the_script_or_the_count(tmp_path):
    jobs = [mk(b) for b in HOSTILE]
    steps = [click("Role"), click("Company"), {"op": "type", "value": "alert"}, {"op": "type", "value": ""}]
    s = run_page(page_for(jobs, tmp_path), steps, tmp_path)
    n = len(HOSTILE)
    assert s[0]["count"] == f"Showing {n} of {n} roles" and s[-1]["count"] == f"Showing {n} of {n} roles"
    assert len(s[2]["rows"]) == n and s[2]["secondTbodyKids"] == 1


@needs_node
def test_count_text_is_only_written_when_it_changes(tmp_path):
    # N1: rewriting identical text after every keystroke can make a screen reader repeat it.
    jobs = [mk("Backend Engineer"), mk("Frontend Engineer"), mk("Designer")]
    steps = [{"op": "type", "value": "e"},          # still 3 of 3
             {"op": "type", "value": "engineer"},   # 2 of 3: a real change
             {"op": "type", "value": "Engineer"},   # still 2 of 3
             {"op": "type", "value": "zzz"},        # 0 of 3: a real change
             {"op": "check", "id": "newOnly", "value": True}]   # still 0 of 3
    out = run_page(page_for(jobs, tmp_path), steps, tmp_path)
    assert [s["count"] for s in out] == ["Showing 3 of 3 roles"] * 2 + ["Showing 2 of 3 roles"] * 2 + \
        ["Showing 0 of 3 roles"] * 2
    assert [s["countWrites"] for s in out] == [0, 0, 1, 1, 2, 2]


def test_every_screen_reader_only_element_sits_inside_the_positioned_scroll_box(tmp_path):
    # R1: .sr is absolutely positioned, so each one needs the positioned .tw box as an ancestor.
    root = dom(page_for([mk("A"), mk("B")], tmp_path))
    sr = [n for n in root.walk() if "sr" in n.attrs.get("class", "").split()]
    assert {n.tag for n in sr} == {"caption", "span"} and len(sr) == 3

    def inside_tw(n):
        while n is not None:
            if "tw" in n.attrs.get("class", "").split():
                return True
            n = n.parent
        return False
    assert all(inside_tw(n) for n in sr)
