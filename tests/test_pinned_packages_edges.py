"""M1-11 tester edge cases: scripts/lock.py failure paths (no network), lock file integrity,
and bypass checks on the workflow, Dockerfile and docs. All offline."""
import importlib.util
import io
import json
import re
import subprocess
import urllib.error
from pathlib import Path

import pytest
import yaml
from packaging.specifiers import SpecifierSet
from packaging.version import Version

ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / "requirements-lock.txt"
RUNTIME = ROOT / "requirements.txt"
SCRIPT = ROOT / "scripts" / "lock.py"
H = "a" * 64


def load_script():
    spec = importlib.util.spec_from_file_location("lock_script_edges", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def mod(tmp_path, monkeypatch):
    m = load_script()
    monkeypatch.setattr(m, "LOCK", tmp_path / "requirements-lock.txt")
    monkeypatch.setattr(m, "ROOT", tmp_path)
    return m


class FakeResp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def pypi(payload):
    return lambda url, **kw: FakeResp(json.dumps(payload).encode())


# --- hashes_for ------------------------------------------------------------------------------

def test_hashes_for_skips_yanked_files(mod, monkeypatch):
    payload = {"urls": [{"digests": {"sha256": H}}, {"digests": {"sha256": "b" * 64}, "yanked": True}]}
    monkeypatch.setattr(mod.urllib.request, "urlopen", pypi(payload))
    assert mod.hashes_for("x", "1") == [H]


def test_hashes_for_uses_https_and_a_timeout(mod, monkeypatch):
    seen = {}

    def fake(url, **kw):
        seen.update(url=url, **kw)
        return FakeResp(json.dumps({"urls": []}).encode())

    monkeypatch.setattr(mod.urllib.request, "urlopen", fake)
    mod.hashes_for("requests", "2.0")
    assert seen["url"].startswith("https://")
    assert seen["timeout"] and seen["context"] is not None


@pytest.mark.parametrize("payload", [
    {"urls": [{"digests": {"md5": "x"}}]},      # non-sha256 digest only
    {"urls": [{}]},                              # file with no digests
    {},                                          # no "urls" key
])
def test_hashes_for_malformed_pypi_response_raises(mod, monkeypatch, payload):
    monkeypatch.setattr(mod.urllib.request, "urlopen", pypi(payload))
    with pytest.raises(KeyError):
        mod.hashes_for("x", "1")


# --- main(): fail loudly, never write a partial or empty lock -------------------------------

def run_main(mod, monkeypatch, resolved, hashes):
    monkeypatch.setattr(mod, "resolve", lambda: resolved)
    monkeypatch.setattr(mod, "hashes_for", hashes)
    mod.main()


def test_main_writes_nothing_when_pypi_errors_midway(mod, monkeypatch):
    def hashes(name, version):
        if name == "b":
            raise urllib.error.URLError("offline")
        return [H]

    with pytest.raises(urllib.error.URLError):
        run_main(mod, monkeypatch, {"a": "1", "b": "2"}, hashes)
    assert not mod.LOCK.exists()


def test_main_keeps_the_old_lock_when_pypi_fails(mod, monkeypatch):
    mod.LOCK.write_text("old-content\n")

    def hashes(name, version):
        raise urllib.error.HTTPError("u", 404, "not found", {}, None)

    with pytest.raises(urllib.error.HTTPError):
        run_main(mod, monkeypatch, {"a": "1"}, hashes)
    assert mod.LOCK.read_text() == "old-content\n"


def test_main_refuses_a_release_with_no_files(mod, monkeypatch):
    mod.LOCK.write_text("old-content\n")
    with pytest.raises(ValueError):
        run_main(mod, monkeypatch, {"a": "1"}, lambda n, v: [])
    assert mod.LOCK.read_text() == "old-content\n"


def test_main_refuses_when_every_file_is_yanked(mod, monkeypatch):
    monkeypatch.setattr(mod.urllib.request, "urlopen",
                        pypi({"urls": [{"digests": {"sha256": H}, "yanked": True}]}))
    monkeypatch.setattr(mod, "resolve", lambda: {"a": "1"})
    with pytest.raises(ValueError):
        mod.main()
    assert not mod.LOCK.exists()


def test_main_output_is_deterministic_regardless_of_resolution_order(mod, monkeypatch):
    hashes = lambda n, v: ["b" * 64, H]
    run_main(mod, monkeypatch, {"zed": "1", "Alpha_x": "2"}, hashes)
    first = mod.LOCK.read_text()
    run_main(mod, monkeypatch, {"Alpha_x": "2", "zed": "1"}, hashes)
    assert mod.LOCK.read_text() == first
    assert first.index("alpha-x==2") < first.index("zed==1")


def test_main_refuses_an_empty_resolution(mod, monkeypatch):
    # If pip's report lists nothing, writing a header-only lock would make the workflow install
    # nothing and fail much later. Expect a loud failure instead.
    mod.LOCK.write_text("old-content\n")
    with pytest.raises(SystemExit):
        run_main(mod, monkeypatch, {}, lambda n, v: [H])
    assert mod.LOCK.read_text() == "old-content\n"


# --- resolve() -------------------------------------------------------------------------------

def test_resolve_propagates_pip_failure(mod, monkeypatch):
    def boom(cmd, **kw):
        raise subprocess.CalledProcessError(1, cmd)

    monkeypatch.setattr(mod.subprocess, "run", boom)
    with pytest.raises(subprocess.CalledProcessError):
        mod.resolve()


def test_resolve_never_installs_and_uses_check_true(mod, monkeypatch):
    calls = []

    def fake(cmd, **kw):
        calls.append((cmd, kw))
        report = Path(cmd[cmd.index("--report") + 1])
        report.write_text(json.dumps({"install": [{"metadata": {"name": "Foo_Bar", "version": "1.2"}}]}))

    monkeypatch.setattr(mod.subprocess, "run", fake)
    assert mod.resolve() == {"foo-bar": "1.2"}
    cmd, kw = calls[0]
    assert "--dry-run" in cmd and "--ignore-installed" in cmd and kw.get("check") is True
    assert str(mod.REQUIREMENTS) in cmd


@pytest.mark.parametrize("report", ["{}", "not json", '{"install": [{"metadata": {}}]}'])
def test_resolve_malformed_report_raises(mod, monkeypatch, report):
    def fake(cmd, **kw):
        Path(cmd[cmd.index("--report") + 1]).write_text(report)

    monkeypatch.setattr(mod.subprocess, "run", fake)
    with pytest.raises((KeyError, ValueError)):
        mod.resolve()


def test_normalise_collapses_separators_and_case(mod):
    assert mod.normalise("Foo__Bar.baz-QUX") == "foo-bar-baz-qux"


# --- the committed lock file -----------------------------------------------------------------

def lock_pins():
    text = LOCK.read_text().replace("\\\n", " ")
    pins = []
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            name, version = line.split()[0].split("==")
            pins.append((name, version))
    return pins


def test_lock_has_no_duplicate_or_unnormalised_names_and_is_sorted():
    names = [n for n, _ in lock_pins()]
    assert len(names) == len(set(names))
    assert all(n == re.sub(r"[-_.]+", "-", n).lower() for n in names)
    assert names == sorted(names)


def test_lock_has_no_insecure_urls_or_index_options():
    text = LOCK.read_text()
    assert "http://" not in text
    for opt in ("--index-url", "--extra-index-url", "--trusted-host", "--find-links", "-i ", "git+", "@ "):
        assert opt not in text


def test_lock_hashes_are_unique_per_package_and_ends_with_newline():
    text = LOCK.read_text()
    assert text.endswith("\n") and not text.endswith("\\\n")
    for block in re.split(r"\n(?=[a-z0-9])", text):
        hashes = re.findall(r"--hash=sha256:([0-9a-f]{64})", block)
        assert len(hashes) == len(set(hashes))


def test_lock_versions_satisfy_requirements_txt_ranges():
    # packaging handles pins like 6.0.4.post1 or 2.35.0rc1 that int() splitting cannot.
    pins = dict(lock_pins())
    for line in RUNTIME.read_text().splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        m = re.fullmatch(r"([A-Za-z0-9._-]+)\s*((?:[<>=!~]=?|===)\s*.+)", line)
        assert m, f"requirement style not handled by this test: {line}"
        name = re.sub(r"[-_.]+", "-", m.group(1)).lower()
        spec = SpecifierSet(m.group(2).replace(" ", ""))
        assert Version(pins[name]) in spec, f"{name} {pins[name]} does not satisfy {spec}"


@pytest.mark.parametrize("name,unsafe", [("urllib3", "2.8.0"), ("urllib3", "1.26.20"), ("pyyaml", "6.0.4"),
                                         ("requests", "2.32.5")])
def test_r8_a_plain_install_cannot_keep_a_version_with_a_known_weakness(name, unsafe):
    """"pip install -r requirements.txt" changes nothing when what is installed satisfies the file."""
    specs = {}
    for line in RUNTIME.read_text().splitlines():
        line = line.split("#", 1)[0].strip()
        m = re.fullmatch(r"([A-Za-z0-9._-]+)\s*(.*)", line)
        if m:
            specs[re.sub(r"[-_.]+", "-", m.group(1)).lower()] = SpecifierSet(m.group(2))
    assert name in specs, f"{name} is not in requirements.txt, so an old one stays"
    assert Version(unsafe) not in specs[name]


def test_r8_the_readme_tells_an_existing_install_to_run_pip_again():
    quick = (ROOT / "README.md").read_text().split("## Quick start")[1].split("\n## ")[0]
    assert "pip install -r requirements.txt" in quick.split("installed the tool before")[1]


def test_version_comparison_handles_post_and_rc_pins():
    # Guards the helper approach above: these pins would crash an int()-based comparison.
    assert Version("6.0.4.post1") in SpecifierSet(">=6.0")
    assert Version("2.35.0rc1") not in SpecifierSet(">=2.35.0")


# MAINTENANCE: this set must be updated with every lock change that adds or removes a
# dependency of requests or PyYAML (for example after a Dependabot re-lock).
EXPECTED_LOCKED_PACKAGES = {"requests", "pyyaml", "urllib3", "idna", "certifi", "charset-normalizer"}


def test_lock_contains_no_package_unreachable_from_requirements_txt():
    got = {n for n, _ in lock_pins()}
    assert got <= EXPECTED_LOCKED_PACKAGES, (
        f"New packages in requirements-lock.txt: {sorted(got - EXPECTED_LOCKED_PACKAGES)}. "
        "If the new dependency is legitimate (a correct regeneration added it), review it and add it "
        "to EXPECTED_LOCKED_PACKAGES in this test file; otherwise the lock has a stray package."
    )


def test_lock_header_matches_script_header():
    mod = load_script()
    assert LOCK.read_text().startswith(mod.HEADER)


# --- bypass checks ---------------------------------------------------------------------------

def install_tokens(line):
    """Tokens of the pip install command inside a workflow `run:` line or a Dockerfile RUN line."""
    return line[line.index("pip install"):].replace('"', " ").replace("'", " ").split()


def assert_locked_install(tokens):
    assert "--require-hashes" in tokens
    assert "--only-binary=:all:" in tokens
    assert "-r" in tokens and tokens[tokens.index("-r") + 1] == "requirements-lock.txt"


def test_no_pip_install_anywhere_in_ci_or_docker_bypasses_the_lock():
    files = list((ROOT / ".github").rglob("*.yml")) + [ROOT / "Dockerfile"]
    seen = 0
    for f in files:
        for line in f.read_text().splitlines():
            if "pip install" in line and not line.lstrip().startswith("#"):
                seen += 1
                try:
                    assert_locked_install(install_tokens(line))
                except AssertionError:
                    pytest.fail(f"{f.name}: {line}")
    assert seen >= 2  # the workflow and the Dockerfile


def test_install_check_is_flag_order_independent():
    assert_locked_install(install_tokens("RUN pip install -r requirements-lock.txt --only-binary=:all: --require-hashes"))
    with pytest.raises(AssertionError):
        assert_locked_install(install_tokens("RUN pip install --require-hashes -r requirements-lock.txt"))


def test_workflow_has_no_other_package_manager_calls():
    # Every `uses:` being pinned to a 40-hex SHA is already locked in tests/test_workflow*.py.
    text = (ROOT / ".github" / "workflows" / "daily.yml").read_text()
    for bad in ("pip3 install", "python -m pip install", "easy_install", "uv pip"):
        assert bad not in text


def test_workflow_cache_if_any_keys_on_the_lock_file():
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "daily.yml").read_text())
    for job in wf["jobs"].values():
        for step in job["steps"]:
            if "setup-python" in step.get("uses", ""):
                dep = step.get("with", {}).get("cache-dependency-path")
                assert dep in (None, "requirements-lock.txt")


def test_dockerfile_copies_lock_before_installing():
    lines = (ROOT / "Dockerfile").read_text().splitlines()
    copy = next(i for i, l in enumerate(lines) if l.startswith("COPY requirements-lock.txt"))
    install = next(i for i, l in enumerate(lines) if l.startswith("RUN pip install"))
    assert copy < install


def test_dockerignore_does_not_exclude_lock_via_any_pattern():
    import fnmatch
    for pat in (ROOT / ".dockerignore").read_text().split():
        assert not fnmatch.fnmatch("requirements-lock.txt", pat), pat


def test_dependabot_pip_entry_covers_root_where_the_lock_lives():
    cfg = yaml.safe_load((ROOT / ".github" / "dependabot.yml").read_text())
    pip = [u for u in cfg["updates"] if u["package-ecosystem"] == "pip"]
    assert len(pip) == 1 and pip[0]["directory"] == "/"
    assert LOCK.parent == ROOT


# --- docs ------------------------------------------------------------------------------------

def test_claude_md_check_command_names_dev_requirements():
    text = (ROOT / "CLAUDE.md").read_text()
    line = next(l for l in text.splitlines() if l.startswith("- Check command"))
    assert "requirements-dev.txt" in line


def test_no_doc_tells_users_to_get_pytest_from_requirements_txt():
    for f in (ROOT / "README.md", ROOT / "CLAUDE.md", ROOT / "docs" / "ui", ROOT / "docs" / "design"):
        paths = [f] if f.is_file() else list(f.rglob("*.md")) if f.exists() else []
        for p in paths:
            for line in p.read_text().splitlines():
                if "pytest" in line and "requirements.txt" in line and "requirements-dev" not in line:
                    # allowed only if it says pytest is NOT in it
                    assert re.search(r"\b(not|no|without|except)\b", line, re.I), f"{p}: {line}"


def test_readme_documents_regenerating_the_lock():
    text = (ROOT / "README.md").read_text()
    assert "python3.12 scripts/lock.py" in text and "requirements-dev.txt" in text
