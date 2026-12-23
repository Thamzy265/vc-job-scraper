"""M1-11 tester: independent checks of review fixes R1-R6 (commit 3a7f880). All offline."""
import importlib.util
import json
import os
import shlex
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "lock.py"
H = "a" * 64


def load_script():
    spec = importlib.util.spec_from_file_location("lock_script_review", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def mod(tmp_path, monkeypatch):
    m = load_script()
    monkeypatch.setattr(m, "LOCK", tmp_path / "requirements-lock.txt")
    monkeypatch.setattr(m, "ROOT", tmp_path)
    return m


def pip_tokens(command):
    return shlex.split(command[command.index("pip install"):])


def assert_locked(tokens):
    assert "--require-hashes" in tokens
    assert "--only-binary=:all:" in tokens
    assert tokens[tokens.index("-r") + 1] == "requirements-lock.txt"


# --- R3: wheels only, in the workflow (as parsed YAML) and the Dockerfile ---------------------

def test_workflow_install_step_is_valid_yaml_and_parsed_command_has_both_flags():
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "daily.yml").read_text())
    runs = [s["run"] for j in wf["jobs"].values() for s in j["steps"] if "pip install" in s.get("run", "")]
    assert len(runs) == 1
    assert isinstance(runs[0], str)
    assert_locked(pip_tokens(runs[0]))


def test_dockerfile_install_line_has_both_flags():
    lines = [l for l in (ROOT / "Dockerfile").read_text().splitlines() if l.startswith("RUN pip install")]
    assert len(lines) == 1
    assert_locked(pip_tokens(lines[0]))


# --- R2: wrong Python exits before any work -----------------------------------------------------

@pytest.mark.parametrize("version", [(3, 11, 9), (3, 13, 0), (2, 7, 18), (4, 0, 0)])
def test_wrong_python_exits_1_before_any_subprocess_or_network_call(mod, monkeypatch, capsys, version):
    def forbidden(*a, **k):
        raise AssertionError("work started on an unsupported Python")

    monkeypatch.setattr(mod.sys, "version_info", version + ("final", 0))
    monkeypatch.setattr(mod.subprocess, "run", forbidden)
    monkeypatch.setattr(mod.urllib.request, "urlopen", forbidden)
    mod.LOCK.write_text("old\n")
    with pytest.raises(SystemExit) as exc:
        mod.main()
    assert exc.value.code == 1
    assert f"{version[0]}.{version[1]}" in capsys.readouterr().err
    assert mod.LOCK.read_text() == "old\n"
    assert not mod.LOCK.with_name(mod.LOCK.name + ".tmp").exists()


# --- R4: the actual subprocess argv -------------------------------------------------------------

def captured_argv(mod, monkeypatch):
    calls = []

    def fake(cmd, **kw):
        calls.append(cmd)
        Path(cmd[cmd.index("--report") + 1]).write_text(
            json.dumps({"install": [{"metadata": {"name": "x", "version": "1"}}]}))

    monkeypatch.setattr(mod.subprocess, "run", fake)
    mod.resolve()
    return calls[0]


def test_resolve_argv_is_isolated_and_pinned_to_pypi_index(mod, monkeypatch):
    cmd = captured_argv(mod, monkeypatch)
    assert "--isolated" in cmd
    assert cmd[cmd.index("--index-url") + 1] == "https://pypi.org/simple/"
    for bad in ("--extra-index-url", "--find-links", "--trusted-host", "--no-index"):
        assert bad not in cmd
    assert cmd[:3] == [mod.sys.executable, "-m", "pip"]


# --- R5: temp file removed on failure ----------------------------------------------------------

def run_main_with(mod, monkeypatch):
    monkeypatch.setattr(mod.sys, "version_info", (3, 12, 0, "final", 0))
    monkeypatch.setattr(mod, "resolve", lambda: {"a": "1"})
    monkeypatch.setattr(mod, "hashes_for", lambda n, v: [H])


def test_tmp_file_removed_and_old_lock_kept_when_write_fails_midway(mod, monkeypatch):
    run_main_with(mod, monkeypatch)
    mod.LOCK.write_text("old\n")
    tmp = mod.LOCK.with_name(mod.LOCK.name + ".tmp")
    real = Path.write_text

    def half_write(self, text, *a, **k):
        real(self, text[:5], *a, **k)   # a partial file is on disk, then the write fails
        raise OSError("disk full")

    monkeypatch.setattr(Path, "write_text", half_write)
    with pytest.raises(OSError):
        mod.main()
    monkeypatch.setattr(Path, "write_text", real)
    assert not tmp.exists()
    assert mod.LOCK.read_text() == "old\n"


def test_tmp_file_removed_when_render_raises(mod, monkeypatch):
    run_main_with(mod, monkeypatch)
    monkeypatch.setattr(mod, "render", lambda pins: (_ for _ in ()).throw(ValueError("boom")))
    mod.LOCK.write_text("old\n")
    with pytest.raises(ValueError):
        mod.main()
    assert not mod.LOCK.with_name(mod.LOCK.name + ".tmp").exists()
    assert mod.LOCK.read_text() == "old\n"


def test_stale_tmp_from_a_crashed_run_is_overwritten_then_removed(mod, monkeypatch):
    run_main_with(mod, monkeypatch)
    tmp = mod.LOCK.with_name(mod.LOCK.name + ".tmp")
    tmp.write_text("stale junk")
    mod.main()
    assert not tmp.exists()
    assert "a==1" in mod.LOCK.read_text()


# --- R6: utf-8 regardless of locale -------------------------------------------------------------

def test_lock_roundtrips_under_a_non_utf8_default_encoding(mod, monkeypatch):
    # A non-ASCII package name must not depend on the locale's default encoding.
    run_main_with(mod, monkeypatch)
    monkeypatch.setattr(mod, "resolve", lambda: {"café": "1"})
    real = Path.write_text
    monkeypatch.setattr(Path, "write_text",
                        lambda self, t, encoding=None, **k: real(self, t, encoding=encoding or "ascii", **k))
    mod.main()
    assert "café" in mod.LOCK.read_bytes().decode("utf-8")
