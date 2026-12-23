"""M1-9: .gitignore, workflow, Dockerfile, Dependabot and README match what the tool does."""
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from conftest import FOUR, PUBLISHED, Sandbox, needs_tools  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


# ---- 4: git-ignore and workflow ---------------------------------------------------
@pytest.mark.parametrize("path", ["output/jobs.csv", "output/report.html", "state/seen.json",
                                  "state/ats_cache.json", "state/seen.json.abc.tmp",
                                  "state/seen.json.damaged", "state/x.tmp", "state/x.damaged"])
def test_output_and_state_are_git_ignored(path):
    r = subprocess.run(["git", "check-ignore", "-q", path], cwd=ROOT)
    assert r.returncode == 0, path


@needs_tools
def test_workflow_adds_named_files_even_when_output_and_state_are_ignored(tmp_path):
    wf = yaml.safe_load((ROOT / ".github/workflows/daily.yml").read_text())
    sb = Sandbox(tmp_path, wf, seed_files={".gitignore": "output/\nstate/\n"})
    sb.bundle(FOUR)
    r = sb.publish()
    assert r.returncode == 0, r.stderr
    assert sb.remote_files() == sorted([".gitignore", "README.md", *PUBLISHED])


def test_workflow_uses_githubs_documented_bot_address():
    raw = (ROOT / ".github/workflows/daily.yml").read_text()
    assert "41898282+github-actions[bot]@users.noreply.github.com" in raw


def test_skipped_file_line_is_a_workflow_warning():
    raw = (ROOT / ".github/workflows/daily.yml").read_text()
    assert 'echo "::warning::Skipping $f' in raw


# ---- 6 and 7: Docker ------------------------------------------------------------
DOCKERFILE = (ROOT / "Dockerfile").read_text()


def test_image_runs_as_a_non_root_user_before_the_entrypoint():
    users = re.findall(r"^USER\s+(\S+)", DOCKERFILE, re.M)
    assert users and users[-1] not in ("root", "0")
    assert DOCKERFILE.index("USER") < DOCKERFILE.index("ENTRYPOINT")


def test_base_image_is_pinned_to_a_patch_version_or_digest():
    base = re.search(r"^FROM\s+(\S+)", DOCKERFILE, re.M).group(1)
    assert re.fullmatch(r"python:3\.12\.\d+-slim(@sha256:[0-9a-f]{64})?", base) or "@sha256:" in base


def test_dependabot_watches_the_dockerfile():
    d = yaml.safe_load((ROOT / ".github/dependabot.yml").read_text())
    assert "docker" in [u["package-ecosystem"] for u in d["updates"]]


# ---- review round: R6, R9, R12, R13 ----------------------------------------------------
def test_dependabot_docker_entry_ignores_python_major_and_minor_bumps():
    updates = yaml.safe_load((ROOT / ".github/dependabot.yml").read_text())["updates"]
    docker = [u for u in updates if u["package-ecosystem"] == "docker"][0]
    assert docker["ignore"] == [{"dependency-name": "python",
                                 "update-types": ["version-update:semver-major",
                                                  "version-update:semver-minor"]}]


@pytest.mark.parametrize("path", [".github/dependabot.yml", "scripts/lock.py", "requirements-lock.txt"])
def test_lock_command_is_written_with_python3_12(path):
    text = (ROOT / path).read_text()
    assert "python3.12 scripts/lock.py" in text
    assert not re.search(r"(?<![\w.])python scripts/lock\.py", text)


def test_workflow_commits_as_the_github_actions_bot():
    raw = (ROOT / ".github/workflows/daily.yml").read_text()
    assert 'git config user.name "github-actions[bot]"' in raw
    assert "job-scan-bot" not in raw


def test_base_image_is_pinned_to_the_index_digest():
    base = re.search(r"^FROM\s+(\S+)", DOCKERFILE, re.M).group(1)
    assert re.fullmatch(r"python:3\.12\.16-slim@sha256:[0-9a-f]{64}", base)


def test_dockerfile_comment_says_dependabot_updates_the_digest():
    assert "digest" in DOCKERFILE.split("FROM")[0].lower()
