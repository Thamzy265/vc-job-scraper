"""Helpers shared by the workflow tests (test_workflow.py, test_workflow_edges.py, test_repo_files.py)."""
import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
COLLECT = "Collect the files to publish"
COMMIT = "Commit state and report"
PUBLISHED = ["state/seen.json", "state/ats_cache.json", "docs/index.html", "output/jobs.csv"]

needs_tools = pytest.mark.skipif(
    shutil.which("bash") is None or shutil.which("git") is None, reason="needs bash and git"
)


def step_by_name(wf, job, name):
    found = [s for s in wf["jobs"][job]["steps"] if s.get("name") == name]
    assert len(found) == 1, f"expected exactly one step named {name!r} in {job}"
    return found[0]


FOUR = {
    "state/seen.json": '{"a": 1}\n',
    "state/ats_cache.json": '{"c": 1}\n',
    "docs/index.html": "<html>report</html>\n",
    "output/jobs.csv": "title,company\n",
}


class Sandbox:
    """Throwaway git world under tmp_path: bare remote, seed clone (someone else), runner clone."""

    def __init__(self, tmp_path, wf, branch="main", seed_files=None):
        self.tmp = tmp_path
        self.branch = branch
        self.wf = wf
        self.shim = tmp_path / "shim"
        self.shim.mkdir()
        self.sleeplog = tmp_path / "sleep.log"
        sleep = self.shim / "sleep"
        sleep.write_text(f'#!/bin/sh\necho "$@" >> "{self.sleeplog}"\n')
        sleep.chmod(sleep.stat().st_mode | stat.S_IXUSR)
        self.env = {
            "PATH": f"{self.shim}:{os.environ['PATH']}",
            "HOME": str(tmp_path / "home"),
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_TERMINAL_PROMPT": "0",
            "LC_ALL": "C",
        }
        (tmp_path / "home").mkdir()
        self.remote = tmp_path / "remote.git"
        self.seed = tmp_path / "seed"
        self.work = tmp_path / "work"
        self.git(tmp_path, "init", "-q", "--bare", f"--initial-branch={branch}", str(self.remote))
        self.git(tmp_path, "init", "-q", f"--initial-branch={branch}", str(self.seed))
        for key, val in (("user.name", "someone"), ("user.email", "someone@example.test")):
            self.git(self.seed, "config", key, val)  # local to the throwaway seed repo only
        self.git(self.seed, "remote", "add", "origin", str(self.remote))
        self.put(self.seed, {"README.md": "hello\n", **(seed_files or {})})
        self.git(self.seed, "add", "-A")
        self.git(self.seed, "commit", "-q", "-m", "init")
        self.git(self.seed, "push", "-q", "origin", f"HEAD:refs/heads/{branch}")
        self.git(tmp_path, "clone", "-q", str(self.remote), str(self.work))
        # NB: no identity configured in `work`: the step under test must do that itself.

    # -- helpers
    def git(self, cwd, *args, check=True):
        return subprocess.run(["git", *args], cwd=cwd, env=self.env, check=check,
                              capture_output=True, text=True).stdout

    @staticmethod
    def put(base, files):
        for rel, content in files.items():
            p = Path(base) / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content)

    def remote_push(self, files, msg="other work"):
        self.git(self.seed, "pull", "-q", "--rebase", "origin", self.branch)
        self.put(self.seed, files)
        self.git(self.seed, "add", "-A")
        self.git(self.seed, "commit", "-q", "-m", msg)
        self.git(self.seed, "push", "-q", "origin", f"HEAD:refs/heads/{self.branch}")

    def remote_files(self):
        out = self.git(self.remote, "ls-tree", "-r", "--name-only", f"refs/heads/{self.branch}")
        return sorted(out.splitlines())

    def remote_show(self, path):
        return self.git(self.remote, "show", f"refs/heads/{self.branch}:{path}")

    def remote_head(self):
        return self.git(self.remote, "rev-parse", f"refs/heads/{self.branch}").strip()

    def script(self, job, name, tag):
        text = step_by_name(self.wf, job, name)["run"]
        path = self.tmp / f"{tag}.sh"
        path.write_text(text)
        return path

    def run(self, script, cwd, extra_env=None):
        cwd = Path(cwd).resolve()
        assert self.tmp.resolve() in cwd.parents or cwd == self.tmp.resolve()
        assert cwd != ROOT and ROOT not in cwd.parents, "never run the scripts inside this repo"
        env = {**self.env, **(extra_env or {})}
        return subprocess.run(["bash", "-e", str(script)], cwd=cwd, env=env,
                              capture_output=True, text=True, timeout=60)

    def publish(self, branch=None):
        script = self.script("publish", COMMIT, "publish")
        return self.run(script, self.work, {"BRANCH": branch if branch is not None else self.branch})

    def bundle(self, files):
        self.put(self.work / "bundle", files)

    def sleeps(self):
        return self.sleeplog.read_text().split() if self.sleeplog.exists() else []

    def rebase_in_progress(self):
        gitdir = self.work / ".git"
        return (gitdir / "rebase-merge").exists() or (gitdir / "rebase-apply").exists()
