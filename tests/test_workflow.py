"""M1-2: the daily workflow is opt-in, least-privilege and pinned. Static checks on the YAML files.
PyYAML reads the key `on` as the boolean True."""
import os
import re
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from conftest import FOUR, Sandbox, needs_tools  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "daily.yml"
DEPENDABOT = ROOT / ".github" / "dependabot.yml"

SHA_USES = re.compile(r"^[\w.-]+/[\w.-]+(/[\w./-]+)?@[0-9a-f]{40}$")
OPT_IN = "github.event_name == 'workflow_dispatch' || vars.DAILY_SCAN == 'true'"
BRANCH_ONLY = "github.ref_type == 'branch'"


@pytest.fixture(scope="module")
def wf():
    return yaml.safe_load(WORKFLOW.read_text())


@pytest.fixture(scope="module")
def raw():
    return WORKFLOW.read_text()


def steps(job):
    return job["steps"]


def uses_steps(wf):
    return [s for j in wf["jobs"].values() for s in j["steps"] if "uses" in s]


def test_triggers_are_schedule_and_manual(wf):
    triggers = wf[True]
    assert "schedule" in triggers and "workflow_dispatch" in triggers


def test_scan_job_runs_only_when_opted_in_or_manual(wf):
    cond = " ".join(str(wf["jobs"]["scan"]["if"]).split())
    assert cond == f"{BRANCH_ONLY} && ({OPT_IN})"


def test_scan_runs_on_branches_only_for_manual_and_scheduled_runs(wf):
    # The ref_type check sits outside the parentheses, so it guards both the manual and the scheduled run.
    cond = " ".join(str(wf["jobs"]["scan"]["if"]).split())
    assert cond.startswith(f"{BRANCH_ONLY} && (") and cond.endswith(")")
    assert cond.count("github.ref_type") == 1


def test_publish_job_waits_for_scan_so_it_is_skipped_with_it(wf):
    assert wf["jobs"]["publish"]["needs"] == "scan"
    assert "if" not in wf["jobs"]["publish"] or "always()" not in wf["jobs"]["publish"]["if"]


def test_runs_cannot_overlap_and_are_not_cancelled(wf):
    conc = wf["concurrency"]
    # One lock per branch: GitHub keeps only one waiting run per group, so a shared group would
    # let a run on one branch replace the waiting run of another.
    assert conc["group"].startswith("daily-job-scan") and "${{ github.ref }}" in conc["group"]
    assert conc["cancel-in-progress"] is False


def test_every_job_stops_after_20_minutes(wf):
    for name, job in wf["jobs"].items():
        assert job["timeout-minutes"] == 20, name


def test_workflow_default_token_has_no_permissions(wf):
    assert wf["permissions"] == {}


def test_only_publish_can_write_and_scan_only_reads(wf):
    assert wf["jobs"]["scan"]["permissions"] == {"contents": "read"}
    assert wf["jobs"]["publish"]["permissions"] == {"contents": "write"}


def test_scan_checkout_does_not_keep_the_token(wf):
    checkout = [s for s in steps(wf["jobs"]["scan"]) if s.get("uses", "").startswith("actions/checkout@")]
    assert len(checkout) == 1
    assert checkout[0]["with"]["persist-credentials"] is False


def test_scan_job_does_not_push(wf):
    text = yaml.dump(wf["jobs"]["scan"])
    assert "git push" not in text and "git commit" not in text


def test_every_checkout_sets_persist_credentials_explicitly(wf):
    for s in uses_steps(wf):
        if s["uses"].startswith("actions/checkout@"):
            assert isinstance(s["with"]["persist-credentials"], bool)


def test_every_action_is_pinned_to_a_full_commit_id_with_version_comment(wf, raw):
    used = uses_steps(wf)
    assert len(used) >= 4
    for s in used:
        assert SHA_USES.match(s["uses"]), s["uses"]
    for line in raw.splitlines():
        if "uses:" in line and not line.strip().startswith("#"):
            assert re.search(r"@[0-9a-f]{40}\s+# v\d+\.\d+\.\d+\s*$", line), line


def publish_run_text(wf):
    return "\n".join(s["run"] for s in steps(wf["jobs"]["publish"]) if "run" in s)


def test_push_takes_in_new_commits_first_with_a_retry(wf):
    run = publish_run_text(wf)
    assert "git pull --rebase" in run
    assert run.index("git pull --rebase") < run.index("git push")
    assert re.search(r"for \w+ in .*; do", run), "push needs a short retry loop"


def test_commit_adds_files_by_name_never_directories(wf):
    run = publish_run_text(wf)
    for name in ("state/seen.json", "state/ats_cache.json", "docs/index.html", "output/jobs.csv"):
        assert name in run
    for line in run.splitlines():
        assert not re.search(r"git add\s+(-A|--all|\.)(\s|$)", line)
        assert not re.search(r"git add\s+\S*(state|docs|output)/?(\s|$)", line)


def test_commit_does_nothing_and_does_not_fail_when_nothing_changed(wf):
    run = publish_run_text(wf)
    assert "git diff --cached --quiet" in run


def test_missing_files_do_not_fail_the_commit_step(wf):
    run = publish_run_text(wf)
    assert re.search(r"-e\s+\"?\$\w+\"?|\[ -f|\[ -e|test -[ef]", run)


def test_dependabot_watches_actions_pip_and_docker_weekly():
    cfg = yaml.safe_load(DEPENDABOT.read_text())
    assert cfg["version"] == 2
    eco = {u["package-ecosystem"]: u for u in cfg["updates"]}
    assert set(eco) == {"github-actions", "pip", "docker"}
    for u in eco.values():
        assert u["schedule"]["interval"] == "weekly"
        assert u["directory"] == "/"


def test_both_checkouts_start_from_the_branch_tip_not_the_trigger_commit(wf):
    # R1: the default is github.sha, fixed when the run was queued; a waiting run or a re-run would
    # scan old state and then fail to push. The full ref, not ref_name.
    for job in ("scan", "publish"):
        checkout = [s for s in wf["jobs"][job]["steps"] if s.get("uses", "").startswith("actions/checkout@")]
        assert len(checkout) == 1, job
        assert checkout[0]["with"]["ref"] == "${{ github.ref }}", job


# --- N3: the publish script copies only regular files, not symlinks, no larger than 10 MB

LIMIT = 10 * 1024 * 1024


@pytest.fixture
def sb(tmp_path, wf):
    return Sandbox(tmp_path, wf)


def _publish(sb, files):
    sb.bundle(files)
    return sb.publish()


@needs_tools
def test_normal_files_are_still_committed(sb):
    result = _publish(sb, FOUR)
    assert result.returncode == 0, result.stderr
    assert {"state/seen.json", "state/ats_cache.json", "docs/index.html", "output/jobs.csv"} <= set(sb.remote_files())


@needs_tools
def test_a_symlink_in_the_bundle_is_not_committed_and_the_run_does_not_fail(sb, tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("token\n")
    sb.bundle({k: v for k, v in FOUR.items() if k != "state/seen.json"})
    os.symlink(secret, sb.work / "bundle" / "state" / "seen.json")
    result = sb.publish()
    assert result.returncode == 0, result.stderr
    assert "state/seen.json" not in sb.remote_files()
    assert "state/seen.json" in result.stdout
    assert "docs/index.html" in sb.remote_files()


@needs_tools
def test_a_file_over_10_mb_is_not_committed_and_the_run_does_not_fail(sb):
    files = dict(FOUR)
    files["docs/index.html"] = "x" * (11 * 1024 * 1024)
    result = _publish(sb, files)
    assert result.returncode == 0, result.stderr
    assert "docs/index.html" not in sb.remote_files()
    assert "docs/index.html" in result.stdout
    assert "state/seen.json" in sb.remote_files()


@needs_tools
def test_a_file_of_exactly_10_mb_is_committed(sb):
    files = dict(FOUR)
    files["output/jobs.csv"] = "x" * LIMIT
    assert _publish(sb, files).returncode == 0
    assert "output/jobs.csv" in sb.remote_files()
