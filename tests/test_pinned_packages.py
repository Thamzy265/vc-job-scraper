"""M1-11: the daily workflow and the Docker image install pinned, hashed packages.
Static checks on the files, plus the lock script's formatting (offline)."""
import importlib.util
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "daily.yml"
DOCKERFILE = ROOT / "Dockerfile"
DOCKERIGNORE = ROOT / ".dockerignore"
LOCK = ROOT / "requirements-lock.txt"
RUNTIME = ROOT / "requirements.txt"
DEV = ROOT / "requirements-dev.txt"
LOCK_SCRIPT = ROOT / "scripts" / "lock.py"

HASH = re.compile(r"^--hash=sha256:[0-9a-f]{64}$")


def norm(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def requirement_names(path):
    names = []
    for line in path.read_text().splitlines():
        line = line.split("#", 1)[0].strip()
        if line and not line.startswith("-"):
            names.append(norm(re.split(r"[<>=!~\[; ]", line, maxsplit=1)[0]))
    return names


def lock_entries():
    """Return {name: (version, [hash, ...])} from the lock file, failing on anything unpinned."""
    text = LOCK.read_text().replace("\\\n", " ")
    entries = {}
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        parts = line.split()
        m = re.fullmatch(r"([A-Za-z0-9][A-Za-z0-9._-]*)==([^\s=]+)", parts[0])
        assert m, f"not an exact pin: {line[:60]}"
        entries[norm(m.group(1))] = (m.group(2), parts[1:])
    return entries


def run_texts(wf):
    return [s["run"] for j in wf["jobs"].values() for s in j["steps"] if "run" in s]


# --- workflow and Docker use the lock file ---------------------------------------------------

def test_workflow_installs_from_the_hashed_lock_file():
    wf = yaml.safe_load(WORKFLOW.read_text())
    installs = [t for t in run_texts(wf) if "pip install" in t]
    assert installs == ["pip install --only-binary=:all: --require-hashes -r requirements-lock.txt"]


def test_workflow_does_not_install_pytest_or_the_loose_list():
    text = WORKFLOW.read_text()
    assert "pytest" not in text
    assert "-r requirements.txt" not in text
    assert "requirements-dev" not in text


def test_dockerfile_installs_only_from_the_hashed_lock_file():
    text = DOCKERFILE.read_text()
    assert re.search(r"^COPY requirements-lock\.txt ", text, re.M)
    installs = [l for l in text.splitlines() if "pip install" in l and not l.lstrip().startswith("#")]
    assert installs == ["RUN pip install --only-binary=:all: --require-hashes -r requirements-lock.txt"]
    assert "pytest" not in text.replace("# Runtime dependencies only (pytest stays out of the image)", "")


def test_dockerignore_does_not_hide_the_lock_file():
    ignored = [l.strip() for l in DOCKERIGNORE.read_text().splitlines()]
    assert "requirements-lock.txt" not in ignored and "requirements*" not in ignored


# --- requirement files -----------------------------------------------------------------------

def test_runtime_list_has_no_pytest_and_dev_list_adds_it():
    assert "pytest" not in requirement_names(RUNTIME)
    assert "-r requirements.txt" in [l.strip() for l in DEV.read_text().splitlines()]
    assert "pytest" in requirement_names(DEV)


def test_lock_file_is_a_txt_file_so_dependabot_reads_it():
    # Dependabot's pip updater reads .txt files; a name like requirements.lock would be skipped.
    assert LOCK.suffix == ".txt"


# --- the lock file ---------------------------------------------------------------------------

def test_every_lock_entry_is_pinned_exactly_with_sha256_hashes():
    entries = lock_entries()
    assert entries
    for name, (_version, hashes) in entries.items():
        assert hashes, f"{name} has no hash"
        for h in hashes:
            assert HASH.match(h), f"{name}: {h}"


def test_lock_file_has_no_option_lines_that_weaken_hash_checking():
    for line in LOCK.read_text().splitlines():
        stripped = line.strip()
        if stripped.startswith("-") and not stripped.startswith("--hash="):
            raise AssertionError(stripped)


def test_lock_covers_everything_requirements_txt_names_and_what_they_pull_in():
    entries = lock_entries()
    for name in requirement_names(RUNTIME):
        assert name in entries, name
    # requests' own dependencies must be pinned too.
    for name in ("urllib3", "idna", "certifi", "charset-normalizer"):
        assert name in entries, name


def test_lock_does_not_contain_test_only_packages():
    entries = lock_entries()
    for name in ("pytest", "pluggy", "iniconfig", "packaging", "pygments"):
        assert name not in entries, name


# --- scripts/lock.py (offline parts) ---------------------------------------------------------

def load_script():
    spec = importlib.util.spec_from_file_location("lock_script", LOCK_SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_script_renders_sorted_pins_with_sorted_unique_hashes():
    mod = load_script()
    a, b = "a" * 64, "b" * 64
    out = mod.render({"Zed_Pkg": ("1.0", [b, a, b]), "alpha": ("2", [a])})
    lines = [l for l in out.splitlines() if not l.startswith("#")]
    assert lines[0] == "alpha==2 \\"
    assert lines[1] == f"    --hash=sha256:{a}"
    assert lines[2] == "zed-pkg==1.0 \\"
    assert lines[3] == f"    --hash=sha256:{a} \\"
    assert lines[4] == f"    --hash=sha256:{b}"
    assert out.startswith("#") and "scripts/lock.py" in out.splitlines()[0]


def test_script_refuses_a_package_with_no_hashes():
    mod = load_script()
    try:
        mod.render({"x": ("1", [])})
    except ValueError:
        return
    raise AssertionError("expected ValueError")


# --- review fixes R1-R6 ----------------------------------------------------------------------

def test_dependabot_groups_all_pip_updates_into_one_pull_request():
    cfg = yaml.safe_load((ROOT / ".github" / "dependabot.yml").read_text())
    pip = next(u for u in cfg["updates"] if u["package-ecosystem"] == "pip")
    groups = pip["groups"]
    assert groups and any(g.get("patterns") == ["*"] for g in groups.values())


def test_lock_script_refuses_to_run_on_another_python(monkeypatch, tmp_path, capsys):
    mod = load_script()
    monkeypatch.setattr(mod, "LOCK", tmp_path / "requirements-lock.txt")
    monkeypatch.setattr(mod, "resolve", lambda: (_ for _ in ()).throw(AssertionError("must not resolve")))
    monkeypatch.setattr(mod.sys, "version_info", (3, 13, 0, "final", 0))
    try:
        mod.main()
    except SystemExit as e:
        assert e.code not in (0, None)
    else:
        raise AssertionError("expected SystemExit")
    err = capsys.readouterr().err.strip()
    assert len(err.splitlines()) == 1 and "3.12" in err
    assert not (tmp_path / "requirements-lock.txt").exists()


def test_resolve_ignores_the_users_pip_config_and_index(monkeypatch):
    mod = load_script()
    calls = []

    def fake(cmd, **kw):
        calls.append(cmd)
        Path(cmd[cmd.index("--report") + 1]).write_text('{"install": []}')

    monkeypatch.setattr(mod.subprocess, "run", fake)
    mod.resolve()
    cmd = calls[0]
    assert "--isolated" in cmd
    assert cmd[cmd.index("--index-url") + 1] == "https://pypi.org/simple/"


def test_no_temp_file_is_left_behind_when_the_final_swap_fails(monkeypatch, tmp_path):
    mod = load_script()
    lock = tmp_path / "requirements-lock.txt"
    monkeypatch.setattr(mod, "LOCK", lock)
    monkeypatch.setattr(mod, "ROOT", tmp_path)
    monkeypatch.setattr(mod, "resolve", lambda: {"a": "1"})
    monkeypatch.setattr(mod, "hashes_for", lambda n, v: ["a" * 64])

    def boom(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr(mod.os, "replace", boom)
    try:
        mod.main()
    except OSError:
        pass
    else:
        raise AssertionError("expected OSError")
    assert list(tmp_path.iterdir()) == []


def test_gitignore_lists_the_lock_temp_file():
    lines = [l.strip() for l in (ROOT / ".gitignore").read_text().splitlines()]
    assert "requirements-lock.txt.tmp" in lines


def test_lock_script_reads_and_writes_text_as_utf8():
    src = LOCK_SCRIPT.read_text(encoding="utf-8")
    calls = re.findall(r"\.(?:read_text|write_text)\(.*", src)
    assert calls
    assert all('encoding="utf-8"' in c for c in calls)
