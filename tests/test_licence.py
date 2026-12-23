"""M1-1: the repo carries an MIT licence and the README links to it."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_licence_file_is_titled_mit():
    # Exact text, holder and year are checked in test_licence_edges.py.
    text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert text.startswith("MIT License")


def test_readme_links_to_licence():
    assert "(LICENSE)" in (ROOT / "README.md").read_text(encoding="utf-8")
