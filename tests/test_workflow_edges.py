"""M1-2 (tester): edge cases for the opt-in daily workflow.

Two kinds of test:

* Structure: parse `.github/workflows/daily.yml` and check what the acceptance criteria promise.
* Behaviour: pull the real `run:` text of the "Collect the files to publish" and "Commit state and
  report" steps out of the YAML and execute it with bash against throwaway git repos in `tmp_path`
  (a bare "remote", a seed clone that plays "someone else", and a "runner" clone). Nothing touches
  the network, this repo's git state, or the user's git configuration. `sleep` is replaced by a
  PATH shim so the retry loop is fast. GitHub runs `run:` steps with `bash -e`, so we do too.

Not testable without GitHub: the `if:` expression is evaluated here by a small stand-in for GitHub's
rules (strings compare case-insensitively, an unset variable is the empty string, no trimming);
artifact upload/download, token scopes at run time, the real schedule, and `ubuntu-latest`'s git.
"""
import os
import re
import shutil
import stat
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "daily.yml"
DEPENDABOT = ROOT / ".github" / "dependabot.yml"
README = ROOT / "README.md"

from conftest import COLLECT, COMMIT, FOUR, PUBLISHED, Sandbox, needs_tools, step_by_name  # noqa: E402,F401


# --------------------------------------------------------------------------- loading


@pytest.fixture(scope="module")
def wf():
    return yaml.safe_load(WORKFLOW.read_text())


@pytest.fixture(scope="module")
def raw():
    return WORKFLOW.read_text()


def all_run_texts(job):
    return [s["run"] for s in job["steps"] if "run" in s]


# --------------------------------------------------------------------------- structure: triggers


def test_only_schedule_and_manual_triggers_so_no_pull_request_can_reach_it(wf):
    # Criterion 1/4. A pull_request(_target) or comment trigger would let outsiders run the job with
    # the write token. The set must be exactly these two.
    assert set(wf[True]) == {"schedule", "workflow_dispatch"}


def test_exactly_one_schedule_entry_with_a_valid_cron(wf):
    entries = wf[True]["schedule"]
    assert len(entries) == 1
    assert valid_cron(entries[0]["cron"]), entries[0]["cron"]


def valid_cron(expr):
    fields = expr.split()
    if len(fields) != 5:
        return False
    limits = [(0, 59), (0, 23), (1, 31), (1, 12), (0, 6)]
    for field, (lo, hi) in zip(fields, limits):
        for part in field.split(","):
            m = re.fullmatch(r"(\*|\d+(?:-\d+)?)(?:/(\d+))?", part)
            if not m:
                return False
            base, step = m.groups()
            if step is not None and int(step) < 1:
                return False
            if base != "*":
                nums = [int(n) for n in base.split("-")]
                if any(n < lo or n > hi for n in nums) or nums != sorted(nums):
                    return False
    return True


@pytest.mark.parametrize("expr", ["17 6 * * *", "*/15 * * * *", "0 0 1 1 0", "0,30 6-8 * * 1-5"])
def test_cron_checker_accepts_valid(expr):
    assert valid_cron(expr)


@pytest.mark.parametrize("expr", ["60 6 * * *", "17 24 * * *", "17 6 * *", "17 6 * * * *", "a b c d e", "5-1 * * * *", "*/0 * * * *"])
def test_cron_checker_rejects_invalid(expr):
    assert not valid_cron(expr)


# --------------------------------------------------------------------------- structure: opt-in gate

OPT_TOKEN = re.compile(r"([\w.]+)\s*==\s*'([^']*)'")


def eval_if(expr, event, daily_scan, ref_type="branch"):
    """A stand-in for GitHub's expression rules for the only operators the gate may use:
    `==` (strings compare case-insensitively), `||`, `&&`, parentheses. `&&` binds tighter than `||`,
    as in Python, so the translation to `and`/`or` keeps GitHub's precedence. Unset variable = ''."""
    ctx = {"github.event_name": event, "vars.DAILY_SCAN": daily_scan, "github.ref_type": ref_type}
    text = " ".join(str(expr).split())

    def sub(m):
        key = m.group(1)
        assert key in ctx, f"gate uses an unexpected context value: {key}"
        return f"_eq({ctx[key]!r}, {m.group(2)!r})"

    py = OPT_TOKEN.sub(sub, text)
    leftover = re.sub(r"_eq\('[^']*', '[^']*'\)", "", py).replace("||", " or ").replace("&&", " and ")
    assert re.fullmatch(r"[\s()]*((or|and)[\s()]*)*", leftover) or re.fullmatch(r"[\s()]*", leftover) or \
        re.sub(r"\b(or|and)\b|[\s()]", "", leftover) == "", f"unsupported gate syntax: {expr!r}"
    py = py.replace("||", " or ").replace("&&", " and ")
    return bool(eval(py, {"_eq": lambda a, b: a.casefold() == b.casefold()}))  # noqa: S307 (checked above)


@pytest.mark.parametrize("value", ["", "false", "0", "1", "yes", " true", "true ", "tru", "trueish", "false-true"])
def test_schedule_run_is_skipped_unless_variable_is_true(wf, value):
    # Unset is '' in GitHub. No trimming: ' true' and 'true ' do not match.
    assert eval_if(wf["jobs"]["scan"]["if"], "schedule", value) is False


@pytest.mark.parametrize("value", ["true", "TRUE", "True"])
def test_schedule_run_goes_ahead_when_variable_is_true_in_any_case(wf, value):
    # GitHub ignores case when comparing strings, so TRUE and True count as "true". See F1 below.
    assert eval_if(wf["jobs"]["scan"]["if"], "schedule", value) is True


@pytest.mark.parametrize("value", ["", "false", "TRUE", "garbage"])
def test_manual_run_always_goes_ahead(wf, value):
    assert eval_if(wf["jobs"]["scan"]["if"], "workflow_dispatch", value) is True


@pytest.mark.parametrize("event", ["schedule", "workflow_dispatch"])
@pytest.mark.parametrize("ref_type", ["tag", "TAG", "Tag", "", "commit"])
def test_nothing_runs_from_a_tag_even_when_opted_in_or_manual(wf, event, ref_type):
    assert eval_if(wf["jobs"]["scan"]["if"], event, "true", ref_type) is False


@pytest.mark.parametrize("ref_type", ["branch", "BRANCH", "Branch"])
def test_ref_type_is_compared_case_insensitively_like_github(wf, ref_type):
    assert eval_if(wf["jobs"]["scan"]["if"], "workflow_dispatch", "", ref_type) is True
    assert eval_if(wf["jobs"]["scan"]["if"], "schedule", "true", ref_type) is True
    assert eval_if(wf["jobs"]["scan"]["if"], "schedule", "", ref_type) is False


def test_gate_requires_a_branch_and_keeps_and_over_or_precedence(wf):
    # The branch check must guard BOTH sides of the `||`: it has to be outside parentheses that
    # hold the `||`. Text `a && b || c` would let a tag run through when the variable is true.
    cond = " ".join(str(wf["jobs"]["scan"]["if"]).split())
    assert re.fullmatch(r"github\.ref_type == 'branch' && \(.*\|\|.*\)", cond), cond
    # every combination, spelled out
    for event in ("schedule", "workflow_dispatch"):
        for var in ("", "true", "false"):
            for ref in ("branch", "tag"):
                want = ref == "branch" and (event == "workflow_dispatch" or var == "true")
                assert eval_if(cond, event, var, ref) is want, (event, var, ref)


def test_gate_stand_in_is_not_vacuous():
    # A gate that always passes, or one that checks the wrong variable, must be told apart.
    assert eval_if("github.event_name == 'workflow_dispatch'", "schedule", "true") is False
    assert eval_if("vars.DAILY_SCAN == 'true'", "schedule", "false") is False
    assert eval_if("github.ref_type == 'branch'", "schedule", "true", "tag") is False
    with pytest.raises(AssertionError):
        eval_if("vars.OTHER == 'true'", "schedule", "true")
    # && binds tighter than ||, and parentheses override it (GitHub's precedence)
    a = "github.event_name == 'schedule'"
    b = "vars.DAILY_SCAN == 'true'"
    c = "github.ref_type == 'tag'"
    assert eval_if(f"{a} || {b} && {c}", "schedule", "false", "branch") is True   # a || (b && c)
    assert eval_if(f"({a} || {b}) && {c}", "schedule", "false", "branch") is False
    assert eval_if(f"{c} && {a} || {b}", "schedule", "true", "branch") is True    # (c && a) || b


def test_gate_is_on_scan_and_publish_has_no_if_so_it_is_skipped_with_scan(wf):
    # `needs: scan` on a skipped job skips the dependant unless it opts out with always()/if.
    assert "if" in wf["jobs"]["scan"]
    publish = wf["jobs"]["publish"]
    assert publish["needs"] == "scan"
    assert "if" not in publish, "an `if` on publish could make a skipped scan still publish"


def test_readme_turn_off_wording_is_true_for_what_the_gate_does(wf):
    # F1: GitHub compares case-insensitively, so "anything other than true" was wrong for TRUE/True.
    # The README must name only values that really switch the scheduled run off, and say so.
    text = " ".join(README.read_text().split())
    m = re.search(r"To turn the daily run off again, (.*?\.)(?: |$)", text)
    assert m, "the turn-off sentence is missing"
    sentence = m.group(1)
    assert "delete the `DAILY_SCAN` variable" in sentence and "`false`" in sentence
    assert "anything other than" not in text and "other than `true`" not in text
    assert not re.search(r"`true`", sentence), "the off-switch sentence must not name `true`"
    assert "manual button still works" in text
    cond = wf["jobs"]["scan"]["if"]
    for off_value in ("", "false"):  # deleted variable reads as '', and `false`
        assert eval_if(cond, "schedule", off_value) is False
        assert eval_if(cond, "workflow_dispatch", off_value) is True  # manual button still works


# --------------------------------------------------------------------------- structure: limits


def test_concurrency_is_workflow_level_only_and_never_cancels(wf):
    assert wf["concurrency"]["cancel-in-progress"] is False
    for name, job in wf["jobs"].items():
        assert "concurrency" not in job, f"{name} overrides the workflow-level lock"


def test_timeouts_are_plain_numbers_not_expressions(wf):
    for name, job in wf["jobs"].items():
        assert job["timeout-minutes"] == 20 and isinstance(job["timeout-minutes"], int), name


def test_no_step_is_allowed_to_fail_silently(wf, raw):
    for name, job in wf["jobs"].items():
        for s in job["steps"]:
            assert not s.get("continue-on-error"), (name, s)
            for run in [s.get("run", "")]:
                assert "|| true" not in run.replace("2>/dev/null || true", ""), (name, run)
    assert "continue-on-error" not in raw


# --------------------------------------------------------------------------- structure: permissions


def test_workflow_default_is_empty_and_scan_is_read_only_in_every_spelling(wf, raw):
    assert wf["permissions"] == {}
    scan_perm = wf["jobs"]["scan"]["permissions"]
    assert isinstance(scan_perm, dict), "a string such as write-all would parse as a str"
    assert scan_perm and all(v in ("read", "none") for v in scan_perm.values()), scan_perm
    assert "write-all" not in raw and "read-all" not in raw
    # exactly one job grants write, and it is publish (comments are not YAML, so read the parsed jobs)
    granting = [n for n, j in wf["jobs"].items() if "write" in yaml.dump(j.get("permissions", {}))]
    assert granting == ["publish"]
    assert not re.search(r"permissions:\s*write", raw) and "contents:write" not in raw


def test_publish_has_only_contents_write(wf):
    assert wf["jobs"]["publish"]["permissions"] == {"contents": "write"}


def test_scan_never_sees_secrets_or_the_token(wf, raw):
    scan_text = yaml.dump(wf["jobs"]["scan"])
    for forbidden in ("secrets.", "github.token", "GITHUB_TOKEN", "GH_TOKEN", "token:"):
        assert forbidden not in scan_text, forbidden
    assert "secrets." not in raw, "the workflow has no need of secrets at all"


def test_only_publish_keeps_the_checkout_token(wf):
    for name, job in wf["jobs"].items():
        checkouts = [s for s in job["steps"] if s.get("uses", "").startswith("actions/checkout@")]
        assert len(checkouts) == 1, name
        keep = checkouts[0]["with"]["persist-credentials"]
        assert keep is (name == "publish"), name


def test_publish_runs_no_python_pip_or_third_party_code(wf):
    publish = wf["jobs"]["publish"]
    text = "\n".join(all_run_texts(publish))
    for forbidden in ("pip", "python", "npm", "curl", "wget", "requirements", "scraper"):
        assert forbidden not in text, forbidden
    allowed = ("actions/checkout@", "actions/download-artifact@")
    for s in publish["steps"]:
        if "uses" in s:
            assert s["uses"].startswith(allowed), s["uses"]


def test_publish_checkout_has_full_history_for_the_rebase(wf):
    checkout = wf["jobs"]["publish"]["steps"][0]
    assert checkout["uses"].startswith("actions/checkout@")
    assert checkout["with"]["fetch-depth"] == 0


# --------------------------------------------------------------------------- structure: scripts, artifact, pins


def test_no_expression_interpolation_inside_any_run_script(wf):
    # `${{ }}` inside a run: is script injection. Values go through env: instead.
    for name, job in wf["jobs"].items():
        for run in all_run_texts(job):
            assert "${{" not in run, (name, run)
            assert "github.event" not in run and "github.head_ref" not in run


def test_branch_reaches_the_script_only_through_env_and_is_always_quoted(wf):
    step = step_by_name(wf, "publish", COMMIT)
    assert step["env"] == {"BRANCH": "${{ github.ref_name }}"}
    for line in step["run"].splitlines():
        if "$BRANCH" in line or "${BRANCH" in line:
            assert re.search(r'"[^"]*\$\{?BRANCH\}?[^"]*"', line), line


def test_artifact_name_and_path_agree_between_upload_and_download(wf):
    up = [s for s in wf["jobs"]["scan"]["steps"] if s.get("uses", "").startswith("actions/upload-artifact@")]
    down = [s for s in wf["jobs"]["publish"]["steps"] if s.get("uses", "").startswith("actions/download-artifact@")]
    assert len(up) == 1 and len(down) == 1
    assert up[0]["with"]["name"] == down[0]["with"]["name"]
    assert up[0]["with"]["path"] == down[0]["with"]["path"] == "bundle"
    assert up[0]["with"]["if-no-files-found"] == "error"
    assert 1 <= up[0]["with"]["retention-days"] <= 7
    # upload runs after the collect step, download before the commit step
    names = [s.get("name") for s in wf["jobs"]["scan"]["steps"]]
    assert names.index(COLLECT) < wf["jobs"]["scan"]["steps"].index(up[0])


def test_every_uses_line_is_a_40_char_commit_id_with_a_version_comment(raw):
    uses_lines = [l for l in raw.splitlines() if re.match(r"\s*-?\s*uses:", l)]
    assert len(uses_lines) == 5  # checkout x2, setup-python, upload, download
    for line in uses_lines:
        assert re.search(r"uses:\s+[\w.-]+/[\w.-]+@[0-9a-f]{40}\s+# v\d+(\.\d+){1,2}\s*$", line), line
        assert "docker://" not in line and "uses: ./" not in line


def test_dependabot_is_not_switched_off_and_sits_where_github_reads_it():
    assert DEPENDABOT.parent == ROOT / ".github"
    cfg = yaml.safe_load(DEPENDABOT.read_text())
    for u in cfg["updates"]:
        assert u.get("open-pull-requests-limit", 5) > 0
        if u["package-ecosystem"] == "docker":   # R6: only python major/minor bumps are ignored
            assert [i["dependency-name"] for i in u["ignore"]] == ["python"]
            assert all("patch" not in t for t in u["ignore"][0]["update-types"])
        else:
            assert "ignore" not in u
        assert u["schedule"]["interval"] == "weekly"


def test_readme_explains_turning_the_daily_run_on_and_off():
    text = README.read_text()
    section = text.split("### Option 2: GitHub Actions", 1)[1].split("\n## ", 1)[0]
    section = " ".join(section.split())  # the README wraps lines
    assert "`DAILY_SCAN`" in section
    assert "`true`" in section
    assert "Settings → Secrets and variables → Actions → Variables" in section
    assert re.search(r"Run workflow.{0,200}works without the variable", section, re.S)
    assert re.search(r"turn the daily run off", section)
    assert re.search(r"delete the `DAILY_SCAN` variable", section)
    assert "Until you do, the scheduled run does nothing" in section


# --------------------------------------------------------------------------- shell harness


@pytest.fixture
def sb(tmp_path, wf):
    return Sandbox(tmp_path, wf)




# --------------------------------------------------------------------------- collect step


@pytest.fixture
def scan_dir(tmp_path, wf):
    d = tmp_path / "scan"
    d.mkdir()
    return d


@needs_tools
def test_collect_copies_the_published_files_and_renames_the_report(sb, scan_dir):
    sb.put(scan_dir, {"state/seen.json": "S", "state/ats_cache.json": "A", "output/jobs.csv": "J", "output/report.html": "R"})
    r = sb.run(sb.script("scan", COLLECT, "collect"), scan_dir)
    assert r.returncode == 0, r.stderr
    got = sorted(str(p.relative_to(scan_dir / "bundle")) for p in (scan_dir / "bundle").rglob("*") if p.is_file())
    assert got == ["docs/index.html", "output/jobs.csv", "state/ats_cache.json", "state/seen.json"]
    assert (scan_dir / "bundle/docs/index.html").read_text() == "R"
    assert (scan_dir / "bundle/state/seen.json").read_text() == "S"


@needs_tools
def test_collect_tolerates_missing_optional_files(sb, scan_dir):
    sb.put(scan_dir, {"output/report.html": "R"})  # first-ever run: no state, no csv
    r = sb.run(sb.script("scan", COLLECT, "collect"), scan_dir)
    assert r.returncode == 0, r.stderr
    got = sorted(str(p.relative_to(scan_dir / "bundle")) for p in (scan_dir / "bundle").rglob("*") if p.is_file())
    assert got == ["docs/index.html"]


@needs_tools
def test_collect_fails_loudly_when_the_report_is_missing(sb, scan_dir):
    # Decision: failing is right. The report is the product. Without this, a run that produced state
    # but no report would upload a non-empty bundle (so `if-no-files-found: error` would not fire) and
    # publish would commit new state with a stale or absent docs/index.html and a green run.
    sb.put(scan_dir, {"state/seen.json": "S", "output/jobs.csv": "J"})
    r = sb.run(sb.script("scan", COLLECT, "collect"), scan_dir)
    assert r.returncode != 0
    assert "report.html" in r.stderr
    assert not (scan_dir / "bundle/docs/index.html").exists()


@needs_tools
def test_collect_ignores_stray_files_and_odd_names(sb, scan_dir):
    sb.put(scan_dir, {
        "output/report.html": "R",
        "state/seen.json": "S",
        "state/seen.json.abc.tmp": "T",
        "state/seen.json.damaged": "D",
        "state/other.json": "O",
        "output/extra.html": "X",
        "state/$(touch PWNED)": "x",
        "state/-A": "x",
        "state/*": "x",
    })
    r = sb.run(sb.script("scan", COLLECT, "collect"), scan_dir)
    assert r.returncode == 0, r.stderr
    got = sorted(str(p.relative_to(scan_dir / "bundle")) for p in (scan_dir / "bundle").rglob("*") if p.is_file())
    assert got == ["docs/index.html", "state/seen.json"]
    assert not (scan_dir / "PWNED").exists()


# --------------------------------------------------------------------------- publish: happy paths


@needs_tools
def test_publish_commits_exactly_the_four_files_by_name(sb):
    sb.bundle(FOUR)
    r = sb.publish()
    assert r.returncode == 0, r.stderr
    assert sb.remote_files() == sorted(["README.md", *PUBLISHED])
    assert sb.remote_show("docs/index.html") == FOUR["docs/index.html"]
    last = sb.git(sb.remote, "log", "-1", "--format=%an|%ae|%s", f"refs/heads/{sb.branch}").strip()
    assert last.startswith("github-actions[bot]|41898282+github-actions[bot]@users.noreply.github.com|Job scan 2")
    # the commit touches only the four paths, the bundle directory itself is never added
    changed = sb.git(sb.remote, "show", "--name-only", "--format=", f"refs/heads/{sb.branch}").split()
    assert sorted(changed) == sorted(PUBLISHED)
    assert sb.git(sb.work, "config", "--local", "user.name").strip() == "github-actions[bot]"


@needs_tools
def test_publish_with_only_some_files_commits_those_and_succeeds(sb):
    sb.bundle({"docs/index.html": "<html/>", "state/seen.json": "{}"})
    r = sb.publish()
    assert r.returncode == 0, r.stderr
    assert sb.remote_files() == ["README.md", "docs/index.html", "state/seen.json"]


@needs_tools
@pytest.mark.parametrize("make_bundle", ["empty", "absent"])
def test_publish_with_nothing_to_commit_exits_zero_without_a_commit(sb, make_bundle):
    if make_bundle == "empty":
        (sb.work / "bundle").mkdir()
    before = sb.remote_head()
    r = sb.publish()
    assert r.returncode == 0, r.stderr
    assert "Nothing to commit" in r.stdout
    assert sb.remote_head() == before
    assert sb.git(sb.work, "rev-parse", "HEAD").strip() == before


@needs_tools
def test_publish_twice_with_the_same_bundle_makes_one_commit(sb):
    sb.bundle(FOUR)
    assert sb.publish().returncode == 0
    head = sb.remote_head()
    r = sb.publish()
    assert r.returncode == 0, r.stderr
    assert "Nothing to commit" in r.stdout
    assert sb.remote_head() == head


@needs_tools
def test_publish_when_files_are_unchanged_from_the_branch_does_not_commit(tmp_path, wf):
    sb = Sandbox(tmp_path, wf, seed_files=FOUR)
    sb.bundle(FOUR)
    before = sb.remote_head()
    r = sb.publish()
    assert r.returncode == 0, r.stderr
    assert "Nothing to commit" in r.stdout
    assert sb.remote_head() == before


@needs_tools
def test_publish_updates_files_that_already_exist_on_the_branch(tmp_path, wf):
    sb = Sandbox(tmp_path, wf, seed_files=FOUR)
    sb.bundle({**FOUR, "state/seen.json": '{"a": 2}\n'})
    r = sb.publish()
    assert r.returncode == 0, r.stderr
    assert sb.remote_show("state/seen.json") == '{"a": 2}\n'
    changed = sb.git(sb.remote, "show", "--name-only", "--format=", f"refs/heads/{sb.branch}").split()
    assert changed == ["state/seen.json"]


# --------------------------------------------------------------------------- publish: stray and odd files


STRAYS = {
    "state/seen.json.abc.tmp": "tmp",
    "state/seen.json.damaged": "damaged",
    "docs/other.md": "other",
    "output/report.html": "raw report",
    "state/notes.txt": "notes",
}


@needs_tools
def test_stray_files_in_the_bundle_are_never_committed(sb):
    sb.bundle({**FOUR, **STRAYS})
    r = sb.publish()
    assert r.returncode == 0, r.stderr
    assert sb.remote_files() == sorted(["README.md", *PUBLISHED])


@needs_tools
def test_stray_files_in_the_working_tree_are_never_committed(sb):
    sb.put(sb.work, STRAYS)  # e.g. a .tmp left by a killed run, a .damaged copy, a hand-made doc
    sb.bundle(FOUR)
    r = sb.publish()
    assert r.returncode == 0, r.stderr
    assert sb.remote_files() == sorted(["README.md", *PUBLISHED])
    assert (sb.work / "state/seen.json.abc.tmp").exists(), "strays are left alone, not deleted"


@needs_tools
def test_strays_alone_do_not_trigger_a_commit(sb):
    sb.put(sb.work, STRAYS)
    sb.bundle(STRAYS)
    before = sb.remote_head()
    r = sb.publish()
    assert r.returncode == 0, r.stderr
    assert "Nothing to commit" in r.stdout
    assert sb.remote_head() == before


@needs_tools
@pytest.mark.parametrize("name", [
    "state/seen.json ", "state/ SEEN.json", "state/seen.JSON", "docs/index.html.bak", "docs/index.htm",
    "state/-A", "state/*", "state/$(touch PWNED)", "state/`touch PWNED`", "state/a;touch PWNED",
    "output/jobs.csv.old", "output/../docs/x.md", "state/ats_cache.json~",
])
def test_odd_file_names_in_the_bundle_are_ignored(sb, name):
    sb.bundle({"state/seen.json": "{}", name: "x"} if name != "output/../docs/x.md" else {"state/seen.json": "{}"})
    r = sb.publish()
    assert r.returncode == 0, r.stderr
    assert sb.remote_files() == ["README.md", "state/seen.json"]
    assert not list(sb.tmp.rglob("PWNED"))


@needs_tools
def test_a_gitignore_for_the_stray_patterns_does_not_stop_the_named_files(tmp_path, wf):
    # M1-9 plans `state/*.tmp` and `state/*.damaged` in .gitignore. Named files must still go in.
    sb = Sandbox(tmp_path, wf, seed_files={".gitignore": "state/*.tmp\nstate/*.damaged\noutput/report.html\n"})
    sb.bundle({**FOUR, **STRAYS})
    r = sb.publish()
    assert r.returncode == 0, r.stderr
    assert sb.remote_files() == sorted([".gitignore", "README.md", *PUBLISHED])


# --------------------------------------------------------------------------- publish: the remote moved


@needs_tools
def test_remote_moved_without_conflict_pushes_after_rebase(sb):
    sb.remote_push({"notes/other.txt": "someone else's work\n"})
    sb.bundle(FOUR)
    r = sb.publish()
    assert r.returncode == 0, r.stderr
    assert sb.remote_files() == sorted(["README.md", "notes/other.txt", *PUBLISHED])
    log = sb.git(sb.remote, "log", "--format=%s", f"refs/heads/{sb.branch}").splitlines()
    assert log[0].startswith("Job scan ") and log[1] == "other work" and log[-1] == "init"
    assert not sb.rebase_in_progress()
    assert sb.sleeps() == []


@needs_tools
def test_remote_moved_in_a_published_file_that_the_bot_did_not_change(tmp_path, wf):
    sb = Sandbox(tmp_path, wf, seed_files={"state/ats_cache.json": "old\n"})
    sb.remote_push({"state/ats_cache.json": "newer\n"})
    sb.bundle({"state/seen.json": "{}"})
    r = sb.publish()
    assert r.returncode == 0, r.stderr
    assert sb.remote_show("state/ats_cache.json") == "newer\n"
    assert sb.remote_show("state/seen.json") == "{}"


@needs_tools
@pytest.mark.parametrize("seeded", [False, True], ids=["add-add", "modify-modify"])
def test_conflicting_change_to_seen_json_fails_after_three_tries_and_loses_nothing(tmp_path, wf, seeded):
    sb = Sandbox(tmp_path, wf, seed_files={"state/seen.json": "base\n"} if seeded else None)
    sb.remote_push({"state/seen.json": "remote version\n"})
    theirs = sb.remote_head()
    sb.bundle({"state/seen.json": "bot version\n", "docs/index.html": "<html/>"})
    r = sb.publish()
    assert r.returncode == 1
    assert "Could not push after 3 tries" in r.stderr
    assert len(sb.sleeps()) == 3 and sb.sleeps()[:2] == ["5", "10"]  # retried with back-off
    # nothing on the remote was lost or overwritten
    assert sb.remote_head() == theirs
    assert sb.remote_show("state/seen.json") == "remote version\n"
    # the runner checkout is left tidy: no rebase half-done, bot commit still there, tree clean
    assert not sb.rebase_in_progress()
    status = sb.git(sb.work, "status", "--porcelain", "--untracked-files=no")
    assert status.strip() == ""
    assert "Job scan" in sb.git(sb.work, "log", "-1", "--format=%s")
    assert sb.git(sb.work, "symbolic-ref", "--short", "HEAD").strip() == sb.branch


@needs_tools
def test_a_push_rejected_once_is_retried_and_then_succeeds(sb):
    hook = sb.remote / "hooks" / "pre-receive"
    flag = sb.tmp / "rejected-once"
    hook.write_text(f'#!/bin/sh\nif [ ! -e "{flag}" ]; then touch "{flag}"; echo busy >&2; exit 1; fi\nexit 0\n')
    hook.chmod(0o755)
    sb.bundle(FOUR)
    r = sb.publish()
    assert r.returncode == 0, r.stderr
    assert sb.sleeps() == ["5"]
    assert sb.remote_files() == sorted(["README.md", *PUBLISHED])


@needs_tools
def test_a_remote_that_always_rejects_fails_the_step_after_three_tries(sb):
    hook = sb.remote / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)
    sb.bundle(FOUR)
    before = sb.remote_head()
    r = sb.publish()
    assert r.returncode == 1
    assert len(sb.sleeps()) == 3
    assert sb.remote_head() == before


# --------------------------------------------------------------------------- publish: branch names


@needs_tools
@pytest.mark.parametrize("branch", ["feat/opt-in-workflow", "release/2026/12", "a-b_c.d"])
def test_branch_names_with_slashes_and_punctuation_work(tmp_path, wf, branch):
    sb = Sandbox(tmp_path, wf, branch=branch)
    sb.remote_push({"x.txt": "moved\n"})
    sb.bundle(FOUR)
    r = sb.publish()
    assert r.returncode == 0, r.stderr
    assert sb.remote_files() == sorted(["README.md", "x.txt", *PUBLISHED])


@needs_tools
@pytest.mark.parametrize("branch", [
    "evil;touch${IFS}PWNED",
    "a$(touch${IFS}PWNED)",
    "b`touch${IFS}PWNED`",
    "c&&touch${IFS}PWNED",
    "d|touch${IFS}PWNED",
])
def test_a_branch_name_with_shell_metacharacters_is_never_executed(tmp_path, wf, branch):
    sb = Sandbox(tmp_path, wf, branch=branch)  # a real branch with that name, to get past git
    sb.bundle(FOUR)
    r = sb.publish()
    assert not list(tmp_path.rglob("PWNED")), "the branch name was executed"
    assert r.returncode == 0, r.stderr
    assert sb.remote_files() == sorted(["README.md", *PUBLISHED])


@needs_tools
def test_a_branch_name_that_does_not_exist_fails_cleanly_without_executing_it(sb):
    sb.bundle(FOUR)
    before = sb.remote_head()
    r = sb.publish(branch="nope;touch${IFS}PWNED")
    assert r.returncode == 1
    assert not list(sb.tmp.rglob("PWNED"))
    assert sb.remote_head() == before
    assert not sb.rebase_in_progress()


# --------------------------------------------------------------------------- the two steps together


@needs_tools
def test_collect_then_publish_end_to_end_ignores_everything_else(sb, scan_dir):
    sb.put(scan_dir, {
        "output/report.html": "<html>R</html>", "output/jobs.csv": "J", "state/seen.json": "S",
        "state/ats_cache.json": "A", "state/seen.json.abc.tmp": "T", "state/seen.json.damaged": "D",
        "docs/other.md": "O", "scraper.py": "print('x')",
    })
    r = sb.run(sb.script("scan", COLLECT, "collect"), scan_dir)
    assert r.returncode == 0, r.stderr
    shutil.copytree(scan_dir / "bundle", sb.work / "bundle")  # what download-artifact does
    r = sb.publish()
    assert r.returncode == 0, r.stderr
    assert sb.remote_files() == sorted(["README.md", *PUBLISHED])
    assert sb.remote_show("docs/index.html") == "<html>R</html>"
