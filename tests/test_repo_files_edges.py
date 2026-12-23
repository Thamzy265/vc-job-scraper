"""M1-9 tester: .gitignore (real git), the publish step, Dockerfile, Dependabot, README wording."""
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from conftest import COMMIT, FOUR, PUBLISHED, Sandbox, needs_tools, step_by_name  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/daily.yml"
WF = yaml.safe_load(WORKFLOW.read_text())
DOCKERFILE = (ROOT / "Dockerfile").read_text()
README = (ROOT / "README.md").read_text()


# ---- .gitignore, checked by real git in a throwaway repo --------------------------------------
@pytest.fixture(scope="module")
def ignore_repo(tmp_path_factory):
    repo = tmp_path_factory.mktemp("ignore")
    (repo / ".gitignore").write_text((ROOT / ".gitignore").read_text())
    env = {"PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin", "HOME": str(repo),
           "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1"}
    subprocess.run(["git", "init", "-q", str(repo)], check=True, env=env)

    def ignored(path):
        r = subprocess.run(["git", "check-ignore", "-q", "--no-index", path], cwd=repo, env=env)
        assert r.returncode in (0, 1), r
        return r.returncode == 0
    return ignored


@pytest.mark.parametrize("path", [
    "output/report.html", "output/jobs.csv", "output/anything.else", "output/sub/deep.txt",
    "state/seen.json", "state/ats_cache.json", "state/x.tmp", "state/x.damaged",
    "state/seen.json.k3j2.tmp", "state/ats_cache.json.damaged", "state/other.json",
    "config.local.yaml", "companies.local.yaml", ".venv/bin/python", "__pycache__/scraper.pyc",
    "tests/__pycache__/x.pyc", ".pytest_cache/v/cache", "qa-artifacts/trace.zip",
    "requirements-lock.txt.tmp",
])
def test_these_are_ignored(ignore_repo, path):
    assert ignore_repo(path), path


@pytest.mark.parametrize("path", [
    "docs/index.html", "docs/status.md", "docs/PLAN.md", "scraper.py", "config.yaml", "companies.yaml",
    "README.md", "Dockerfile", ".dockerignore", ".gitignore", "requirements.txt", "requirements-lock.txt",
    "requirements-dev.txt", ".github/workflows/daily.yml", ".github/dependabot.yml", "tests/test_x.py",
    "scripts/lock.py", "LICENSE", "CLAUDE.md", "docs/qa/M1.md", "docs/qa/M1/screens/a.png",
])
def test_these_are_not_ignored(ignore_repo, path):
    assert not ignore_repo(path), path


def test_no_tracked_file_is_matched_by_gitignore():
    out = subprocess.run(["git", "ls-files", "-ci", "--exclude-standard"], cwd=ROOT,
                         capture_output=True, text=True, check=True).stdout
    assert out.split() == []


def test_gitignore_has_no_blanket_rule_that_would_hide_the_published_page():
    lines = [l.strip() for l in (ROOT / ".gitignore").read_text().splitlines()
             if l.strip() and not l.startswith("#")]
    assert not {"docs/", "docs", "docs/*", "*.html", "*.csv", "*.json", "*"} & set(lines)


# ---- the publish step ---------------------------------------------------------------------------
def publish_run_text():
    return step_by_name(WF, "publish", COMMIT)["run"]


def test_every_git_add_in_the_workflow_forces_and_names_a_file():
    raw = WORKFLOW.read_text()
    adds = re.findall(r"git add ([^\n;&|]*)", raw)
    assert adds, "the workflow no longer adds anything"
    for args in adds:
        toks = args.split()
        assert "-f" in toks or "--force" in toks, args
        assert not {"-A", "--all", ".", "-u", "*", "state", "state/", "output", "output/",
                    "docs", "docs/"} & set(toks), args
        paths = [t for t in toks if not t.startswith("-")]
        assert len(paths) == 1 and (paths[0] == '"$f"' or paths[0] in PUBLISHED), args


def test_the_loop_only_ever_covers_the_four_named_files():
    m = re.search(r"for f in ([^;]+); do", publish_run_text())
    assert m and m.group(1).split() == PUBLISHED


def test_no_other_workflow_step_stages_or_commits_anything():
    for job, body in WF["jobs"].items():
        for st in body["steps"]:
            if st is step_by_name(WF, "publish", COMMIT):
                continue
            assert "git add" not in st.get("run", "") and "git commit" not in st.get("run", ""), (job, st)


def test_skip_line_is_a_warning_and_the_old_plain_line_is_gone():
    run = publish_run_text()
    assert 'echo "::warning::Skipping $f: not a regular file, or larger than 10 MB."' in run
    assert re.search(r'^\s*echo "Skipping', run, re.M) is None


def test_the_ten_megabyte_and_regular_file_guards_are_unchanged():
    run = publish_run_text()
    assert '[ -f "$src" ] && [ ! -L "$src" ] && [ ! -L "bundle/${f%/*}" ]' in run
    assert '[ "$(wc -c < "$src")" -le 10485760 ]' in run


IGNORE = "output/\nstate/\nstate/*.tmp\nstate/*.damaged\n"


@needs_tools
def test_strays_in_ignored_folders_are_never_committed(tmp_path):
    sb = Sandbox(tmp_path, WF, seed_files={".gitignore": IGNORE})
    sb.bundle(FOUR)
    sb.put(sb.work, {"output/report.html": "<html/>", "state/seen.json.abc.tmp": "x",
                     "state/seen.json.damaged": "x", "state/extra.json": "{}",
                     "state/sub/deep.json": "{}"})
    r = sb.publish()
    assert r.returncode == 0, r.stderr
    assert sb.remote_files() == sorted([".gitignore", "README.md", *PUBLISHED])


@needs_tools
def test_only_one_file_in_the_bundle_and_everything_ignored_still_publishes_it(tmp_path):
    sb = Sandbox(tmp_path, WF, seed_files={".gitignore": IGNORE})
    sb.bundle({"state/seen.json": "{}\n"})
    assert sb.publish().returncode == 0
    assert sb.remote_files() == sorted([".gitignore", "README.md", "state/seen.json"])


@needs_tools
def test_a_symlink_in_the_bundle_is_skipped_with_a_warning_even_when_the_path_is_ignored(tmp_path):
    sb = Sandbox(tmp_path, WF, seed_files={".gitignore": IGNORE})
    sb.bundle({k: v for k, v in FOUR.items() if k != "state/seen.json"})
    (sb.work / "bundle/state/seen.json").symlink_to("/etc/hosts")
    r = sb.publish()
    assert r.returncode == 0, r.stderr
    assert "::warning::Skipping state/seen.json" in r.stdout
    assert "state/seen.json" not in sb.remote_files()
    assert "state/ats_cache.json" in sb.remote_files()


@needs_tools
@pytest.mark.parametrize("size, kept", [(10 * 1024 * 1024, True), (10 * 1024 * 1024 + 1, False)])
def test_ten_megabyte_boundary_under_ignore_rules(tmp_path, size, kept):
    sb = Sandbox(tmp_path, WF, seed_files={".gitignore": IGNORE})
    sb.bundle({k: v for k, v in FOUR.items() if k != "output/jobs.csv"})
    big = sb.work / "bundle/output/jobs.csv"
    big.parent.mkdir(parents=True, exist_ok=True)
    big.write_bytes(b"x" * size)
    r = sb.publish()
    assert r.returncode == 0, r.stderr
    assert ("output/jobs.csv" in sb.remote_files()) is kept
    assert ("::warning::Skipping output/jobs.csv" in r.stdout) is (not kept)


@needs_tools
def test_a_run_with_nothing_new_still_says_nothing_to_commit_when_files_are_ignored(tmp_path):
    sb = Sandbox(tmp_path, WF, seed_files={".gitignore": IGNORE})
    sb.bundle(FOUR)
    assert sb.publish().returncode == 0
    head = sb.remote_head()
    sb.bundle(FOUR)
    r = sb.publish()
    assert r.returncode == 0 and "Nothing to commit." in r.stdout
    assert sb.remote_head() == head


@needs_tools
def test_the_commit_is_made_with_the_github_bot_identity(tmp_path):
    sb = Sandbox(tmp_path, WF, seed_files={".gitignore": IGNORE})
    sb.bundle(FOUR)
    assert sb.publish().returncode == 0
    who = sb.git(sb.remote, "log", "-1", "--format=%an <%ae>", f"refs/heads/{sb.branch}").strip()
    assert who == "github-actions[bot] <41898282+github-actions[bot]@users.noreply.github.com>"


# ---- Dockerfile -----------------------------------------------------------------------------------
def instructions():
    """(line number, INSTRUCTION, rest) with continuation lines joined."""
    out, buf, start = [], "", 0
    for n, line in enumerate(DOCKERFILE.splitlines(), 1):
        if not buf and (not line.strip() or line.lstrip().startswith("#")):
            continue
        if not buf:
            start = n
        buf += line.rstrip("\\").strip() + " "
        if not line.rstrip().endswith("\\"):
            kw, _, rest = buf.strip().partition(" ")
            out.append((start, kw.upper(), rest))
            buf = ""
    return out


def test_one_user_instruction_after_every_step_that_needs_root():
    ins = instructions()
    users = [i for i in ins if i[1] == "USER"]
    assert len(users) == 1 and users[0][2] not in ("root", "0", "0:0")
    u = users[0][0]
    for n, kw, rest in ins:
        if kw in ("RUN", "COPY", "ADD", "WORKDIR", "ENV", "VOLUME"):
            assert n < u, f"{kw} on line {n} runs after USER"
        if kw in ("ENTRYPOINT", "CMD"):
            assert n > u


def test_the_user_that_runs_is_the_one_that_was_created_and_owns_both_folders():
    ins = instructions()
    user = [r for _, kw, r in ins if kw == "USER"][0]
    run = " ".join(r for _, kw, r in ins if kw == "RUN" and "useradd" in r)
    assert re.search(rf"useradd\b.*\b{re.escape(user)}\s*(&&|$)", run), run
    assert "--uid 1000" in run
    assert f"chown {user}:{user} /app/output /app/state" in run
    assert run.index("useradd") < run.index("mkdir") < run.index("chown")


def test_folders_are_owned_before_they_are_declared_as_volumes():
    ins = instructions()
    chown = [n for n, kw, r in ins if kw == "RUN" and "chown" in r][0]
    vol = [n for n, kw, r in ins if kw == "VOLUME"][0]
    assert chown < vol   # changes made to a path after VOLUME are thrown away by Docker


def test_volumes_and_entrypoint_are_the_same_as_before():
    assert 'VOLUME ["/app/output", "/app/state"]' in DOCKERFILE
    assert 'ENTRYPOINT ["python", "scraper.py"]' in DOCKERFILE
    assert "WORKDIR /app" in DOCKERFILE


def test_lock_install_line_is_unchanged():
    # regression lock: M1-11 reviewer R-series relies on exactly these flags
    assert "RUN pip install --only-binary=:all: --require-hashes -r requirements-lock.txt\n" in DOCKERFILE


def test_only_the_runtime_files_are_copied_in_and_no_state_or_output():
    copies = [r for _, kw, r in instructions() if kw == "COPY"]
    flat = " ".join(copies)
    assert "state" not in flat and "output" not in flat and "tests" not in flat
    assert "scraper.py" in flat and "requirements-lock.txt" in flat


def test_every_from_has_a_full_patch_version_or_a_digest_and_never_latest():
    froms = [r.split()[0] for _, kw, r in instructions() if kw == "FROM"]
    assert froms
    for base in froms:
        assert ":latest" not in base and ":" in base or "@sha256:" in base, base
        assert re.search(r":\d+\.\d+\.\d+(-[\w.]+)?(@sha256:[0-9a-f]{64})?$", base) or \
            re.search(r"@sha256:[0-9a-f]{64}$", base), base


def test_base_image_python_minor_matches_the_lock_script_requirement():
    base = [r for _, kw, r in instructions() if kw == "FROM"][0]
    assert base.startswith("python:3.12.")   # scripts/lock.py refuses anything but 3.12


def test_dockerignore_keeps_local_output_and_state_out_of_the_build():
    lines = (ROOT / ".dockerignore").read_text().split()
    assert "output" in lines and "state" in lines


def test_readme_says_the_image_user_id_that_the_dockerfile_creates():
    uid = re.search(r"--uid (\d+)", DOCKERFILE).group(1)
    assert f"(id {uid})" in README


# ---- Dependabot ------------------------------------------------------------------------------------
def test_dependabot_docker_entry_points_at_the_folder_that_holds_the_dockerfile():
    updates = yaml.safe_load((ROOT / ".github/dependabot.yml").read_text())["updates"]
    docker = [u for u in updates if u["package-ecosystem"] == "docker"]
    assert len(docker) == 1
    assert docker[0]["directory"] == "/" and (ROOT / "Dockerfile").exists()
    assert docker[0]["schedule"]["interval"] in ("daily", "weekly", "monthly")


def test_dependabot_pip_entry_and_its_group_are_untouched():
    updates = yaml.safe_load((ROOT / ".github/dependabot.yml").read_text())["updates"]
    pip = [u for u in updates if u["package-ecosystem"] == "pip"]
    assert len(pip) == 1 and pip[0]["groups"]["pip-updates"]["patterns"] == ["*"]
    assert len({u["package-ecosystem"] for u in updates}) == len(updates)


# ---- README -----------------------------------------------------------------------------------------
def code_blocks():
    return re.findall(r"```[^\n]*\n(.*?)```", README, re.S)


def test_every_docker_run_in_the_readme_mounts_output_and_state():
    runs = [b for b in code_blocks() if "docker run" in b]
    assert len(runs) >= 3
    for b in runs:
        flat = b.replace("\\\n", " ")
        for line in [l for l in flat.splitlines() if "docker run" in l]:
            assert '-v "$PWD/output:/app/output"' in line, line
            assert '-v "$PWD/state:/app/state"' in line, line


def test_the_folders_are_created_before_the_first_docker_run_and_in_the_cron_line():
    assert README.index("mkdir -p output state") < README.index("docker run")
    cron = [l for l in README.splitlines() if l.startswith("17 6 * * *")][0]
    assert cron.index("mkdir -p output state") < cron.index("docker run")


def test_the_first_docker_block_creates_the_folders_inside_the_same_block():
    first = [b for b in code_blocks() if "docker run" in b][0]
    assert first.index("mkdir -p output state") < first.index("docker run")


def test_no_docker_run_in_the_readme_runs_as_root_explicitly():
    assert "--user root" not in README and "--user 0" not in README and "-u root" not in README


@pytest.mark.parametrize("stale", [
    "saved boards kept", "rounded up to a minute", "each is rounded up", "60 to 120",
    "branch protection or a ruleset", "owned by root. To refuse", "root-owned folder",
    "Go, Postgres",
])
def test_stale_readme_phrases_are_gone(stale):
    assert stale.lower() not in README.lower()


def test_the_scraper_and_docs_do_not_claim_saved_boards_were_kept():
    assert "saved boards kept" not in (ROOT / "scraper.py").read_text()


def test_readme_explains_min_score_and_the_location_filter_with_the_shipped_numbers():
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text())
    assert f"The shipped value is `{cfg['min_score']}`" in README
    for key in ("min_score", "include_locations", "exclude_locations", "accept_unspecified_remote"):
        assert f"`{key}`" in README


def test_readme_lock_commands_all_use_python_3_12():
    for line in README.splitlines():
        if "scripts/lock.py" in line and line.lstrip().startswith(("python", "$ python")):
            assert line.lstrip().startswith("python3.12 "), line


def test_readme_lock_install_command_matches_the_dockerfile_flags():
    assert "pip install --only-binary=:all: --require-hashes -r requirements-lock.txt" in README


def test_readme_names_the_two_buttons_and_the_push_blocking_rules():
    for phrase in ("Enable workflow", "Run workflow", "second green button", "pull requests",
                   "status check", "signed commit", "bypass"):
        assert phrase in README, phrase


def test_readme_says_a_public_fork_shows_committed_settings():
    assert "a public fork shows them to everyone" in README


def test_readme_tells_the_all_flag_does_not_record_seen():
    assert "does not mark roles as seen" in README


# (old personal-profile words: covered by the tracked-file scan in test_no_old_profile.py)


# ---- CLAUDE.md line about docs/index.html -----------------------------------------------------------
CLAUDE = (ROOT / "CLAUDE.md").read_text()


def test_claude_md_says_the_workflow_writes_docs_index_and_names_the_variable():
    line = [l for l in CLAUDE.splitlines() if "docs/index.html" in l][0]
    assert "daily workflow" in line and "DAILY_SCAN" in line and "Do not edit it by hand" in line
    assert "DAILY_SCAN" in WORKFLOW.read_text()


def test_claude_md_condition_matches_when_the_workflow_really_publishes():
    line = [l for l in CLAUDE.splitlines() if "docs/index.html" in l][0]
    scan_cond = " ".join(str(j.get("if", "")) for j in WF["jobs"].values())
    assert "workflow_dispatch" in scan_cond
    assert "manual" in line.lower() or "run workflow" in line.lower()
