"""M1-9: the README says what the tool does."""
import re
from pathlib import Path

import pytest

README = (Path(__file__).resolve().parents[1] / "README.md").read_text()


def test_readme_docker_commands_create_the_folders_first():
    assert "mkdir -p output state" in README
    for m in re.finditer(r"docker run", README):
        before = README[:m.start()]
        assert before.rfind("mkdir -p output state") != -1


@pytest.mark.parametrize("phrase", [
    "min_score", "Enable workflow", "second green button", "status checks", "signed commits",
    "python3.12", "fresh virtual environment", "Dependabot", "public fork",
])
def test_readme_mentions(phrase):
    assert phrase in README


def test_readme_does_not_claim_minute_rounding():
    assert "rounded up" not in README


# ---- review round: R1, R3, R4, R5, R11 ----------------------------------------------------
def _option2():
    return README.split("### Option 2: GitHub Actions")[1].split("## Updating the pinned packages")[0]


def test_fork_step_says_to_enable_the_scheduled_workflow():
    opt = _option2()
    step3 = opt.index("3. Open the **Actions** tab")
    step5 = opt.index("5. To turn on the daily run")
    between = opt[step3:step5]
    # a new step 4 after step 3, before the variable step
    assert "\n4. " in between
    assert "Daily job scan" in between and "Enable workflow" in between
    assert "disabled" in between and "scheduled" in between


def test_how_to_tell_the_daily_run_is_on_names_the_banner_and_the_next_run():
    tail = _option2().split("To tell that the daily run is on")[1].split("\n\n")[0]
    assert "DAILY_SCAN" in tail
    assert "disabled" in tail and "banner" in tail
    assert "within a day or two" in tail and "06:17" not in tail


def test_dependabot_on_a_fork_names_advanced_security():
    para = README.split("In a fork, Dependabot is off")[1].split("\n\n")[0]
    assert "Advanced Security" in para and "Dependabot version updates" in para
    assert "Code security" not in README


def test_push_rule_advice_leads_with_the_dependable_fix():
    para = README.split("The run pushes its results to the branch it runs on.")[1].split("\n\n")[0]
    para = " ".join(para.split())
    for rule in ("Restrict updates", "Lock branch", "Restrict who can push"):
        assert rule in para
    assert "turn the rule off" in para or "turn it off" in para
    assert "exclude" in para
    bypass = para.index("bypass")
    assert para.index("without") < bypass or para.index("turn the rule off") < bypass
    assert "if your ruleset offers it" in para.lower()


def test_docker_section_explains_the_unwritable_folder_check():
    docker = README.split("## Run it with Docker")[1].split("## ")[0]
    assert 'sudo chown -R "$(id -u):$(id -g)" output state' in docker
    assert "--user" in docker   # kept for the "different user id" sentence


def test_readme_recommends_a_separate_clone_for_local_runs_with_a_workflow_fork():
    para = [p for p in README.split("\n\n") if "separate clone" in p]
    assert para and "bot" in para[0] and "output" in para[0] and "state" in para[0]


# ---- M1-14 review: R9 and the failed scheduled run ------------------------------------------
def test_r9_the_csv_sentence_says_a_formula_after_a_tab_is_made_safe_too():
    sentence = " ".join(README.split("`output/jobs.csv` holds the same data.")[1].split("\n\n")[0].split())
    after = sentence.split("or has one of those after")[1].split(")")[0]
    assert "tab" in after, after
    assert "tab" in sentence.split("straight after")[1].split(")")[0]


def test_a_failed_scheduled_run_keeps_the_last_published_report():
    text = " ".join(_option2().split())
    assert "fails" in text and "the last published report stays" in text
