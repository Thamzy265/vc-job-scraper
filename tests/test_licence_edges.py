"""M1-1 edge checks: exact SPDX MIT text, holder, README link, no conflicting claims.

Canonical text: https://spdx.org/licenses/MIT.html (standard MIT, with the
"MIT License" title line and a copyright line).
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

COPYRIGHT_RE = re.compile(r"^Copyright \(c\) 2026(-\d{4})? Thamzy265$")

# Standard MIT body (everything after the copyright line).
CANONICAL_BODY = """Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""


def _licence() -> str:
    return (ROOT / "LICENSE").read_text(encoding="utf-8")


def _split(text: str):
    """Return (title, copyright line, body) of the licence text."""
    title, rest = text.replace("\r\n", "\n").split("\n\n", 1)
    copyright_line, body = rest.split("\n\n", 1)
    return title, copyright_line, body


def test_licence_text_is_exactly_canonical_mit():
    title, copyright_line, body = _split(_licence())
    assert title == "MIT License"
    assert COPYRIGHT_RE.match(copyright_line), copyright_line
    assert body == CANONICAL_BODY


def test_licence_is_utf8_ascii_with_single_trailing_newline():
    raw = (ROOT / "LICENSE").read_bytes()
    raw.decode("ascii")
    assert raw.endswith(b"\n") and not raw.endswith(b"\n\n")
    assert not raw.startswith(b"\xef\xbb\xbf")


def test_exactly_one_copyright_line_with_year_and_holder():
    lines = [ln for ln in _licence().splitlines() if ln.startswith("Copyright")]
    assert len(lines) == 1 and COPYRIGHT_RE.match(lines[0]), lines


def test_no_placeholder_text_left_in_licence():
    low = _licence().lower()
    for bad in ("<year>", "<copyright", "[year]", "[fullname]", "yyyy", "todo", "tbd"):
        assert bad not in low


def test_readme_licence_section_names_mit_and_link_resolves():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    m = re.search(r"^## Licence\s*\n+(.+)$", readme, re.M)
    assert m, "README has no '## Licence' heading"
    line = m.group(1)
    assert "MIT" in line
    link = re.search(r"\]\(([^)]+)\)", line)
    assert link, f"README licence line has no markdown link: {line!r}"
    target = link.group(1)
    assert target == "LICENSE"
    assert (ROOT / target).is_file()


def test_no_other_licence_claims_in_source_and_config():
    # Real licence claims only (not prose in docs/): a non-MIT SPDX tag,
    # "All rights reserved", or a Copyright line outside LICENSE.
    own = {Path(__file__).resolve(), (ROOT / "tests" / "test_licence.py").resolve()}
    files = [ROOT / "scraper.py", ROOT / "Dockerfile"]
    files += ROOT.glob("*.yaml")
    files += (ROOT / ".github").rglob("*.y*ml")
    files += (ROOT / "tests").rglob("*.py")
    spdx = re.compile(r"SPDX-License-Identifier:\s*(\S+)", re.I)
    rights = re.compile(r"all rights reserved", re.I)
    copyright_line = re.compile(r"^\s*[#/*]*\s*Copyright\s*(\(c\)|\u00a9|\d{4})", re.I | re.M)
    hits = []
    for p in files:
        if not p.is_file() or p.resolve() in own:
            continue
        text = p.read_text(encoding="utf-8", errors="ignore")
        rel = p.relative_to(ROOT)
        hits += [f"{rel}: SPDX {m.group(1)}" for m in spdx.finditer(text) if m.group(1) != "MIT"]
        hits += [f"{rel}: {m.group(0)}" for m in rights.finditer(text)]
        hits += [f"{rel}: {m.group(0).strip()}" for m in copyright_line.finditer(text)]
    assert hits == []


def test_only_one_licence_file_at_root():
    names = {p.name.upper() for p in ROOT.iterdir() if p.is_file()}
    others = {n for n in names if n.startswith(("LICENSE", "LICENCE", "COPYING"))} - {"LICENSE"}
    assert not others
