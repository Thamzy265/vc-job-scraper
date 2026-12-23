"""M1-9 QA Q-1: the start-up check really opens each existing output file, and a write
failure during the report step is one line, exit 1, with nothing recorded as seen.

Offline. On Docker Desktop for Mac os.access() says True for a read-only file, so these
tests make os.access lie and check that the real open is what decides.
"""
import builtins
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import scraper  # noqa: E402
from test_review_fixes_edges import world, main, lone_line, FIX  # noqa: E402,F401


@pytest.mark.parametrize("name", ["report.html", "jobs.csv"])
def test_file_that_access_calls_writable_but_open_refuses_stops_with_one_line(
        world, capsys, monkeypatch, name):
    world.out.mkdir()
    world.state.mkdir()
    f = world.out / name
    f.write_text("old")
    real_open = builtins.open

    def fake_open(file, mode="r", *a, **kw):
        if Path(file) == f and "a" in mode:
            raise PermissionError(13, "Permission denied", str(file))
        return real_open(file, mode, *a, **kw)
    monkeypatch.setattr(os, "access", lambda *a, **k: True)
    monkeypatch.setattr(builtins, "open", fake_open)
    monkeypatch.setattr(Path, "open", lambda self, mode="r", *a, **kw: fake_open(self, mode, *a, **kw))
    assert main(world) == 1
    assert world.sess.calls == []
    cap, err = lone_line(capsys)
    assert len(err) == 1 and name in err[0] and FIX in err[0]
    assert "Scanning" not in cap.out
    assert f.read_text() == "old"


def test_probe_leaves_existing_file_unchanged(tmp_path):
    f = tmp_path / "report.html"
    f.write_bytes(b"keep me")
    before = f.stat().st_mtime_ns
    scraper.check_writable_file(f)
    assert f.read_bytes() == b"keep me" and f.stat().st_mtime_ns == before


def test_write_failure_in_report_step_is_one_line_exit_1_and_seen_untouched(
        world, capsys, monkeypatch):
    world.state.mkdir()
    (world.state / "seen.json").write_text('{"old|k": "2026-01-01"}\n')
    before = (world.state / "seen.json").read_bytes()

    def boom(jobs, path, stats):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(scraper, "write_html", boom)
    assert main(world) == 1
    cap, err = lone_line(capsys)
    assert len(err) == 1 and "No space left" in err[0]
    assert (world.state / "seen.json").read_bytes() == before
