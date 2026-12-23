# Release

## Fresh history at release

The PM decided (D8, 2026-12-11) that the public repository starts from fresh history, so nothing from the old personal search profile can be found in it. The words of the old profile are kept only in a git-ignored local file (D9, 2026-12-15); no word and no hash of one is in the tracked tree.

Never push the old history anywhere. GitHub keeps unreachable commits viewable by their id, so anything once pushed can be found again.

How it is made at release:

1. Make sure the local word list exists: `.old-profile-words.txt` in the project root (one entry per line; a line starting with `#` is a comment; saved as UTF-8; entries may contain spaces or symbols and are matched literally, case-insensitively, and not inside a longer word, except that a space also matches a line break, other spacing, a hyphen or an underscore), or a file named by the env var `OLD_PROFILE_WORDS_FILE`. It is git-ignored and Docker-ignored; never commit it. Then run the full suite, `python -m pytest -q`, and make sure the old-profile check ran: `python -m pytest -q tests/test_no_old_profile.py -rs` must show passes and no skip. Without the list the check skips, and that is not good enough for a release. A list that is there but cannot be used (a folder, unreadable, not UTF-8, no entries) makes the check fail with a message that says why.
2. Check every screenshot under `docs/qa/*/screens/` by eye. The text check cannot read images.
3. Build the public repository in a NEW folder outside this one, so no old object can be in it. Replace the angle-bracket parts. Run this block from this project's root:

   ```
   (
     set -eu
     set -o pipefail
     mkdir ../vc-job-scraper-public
     git archive <cleaned commit> | tar -x -C ../vc-job-scraper-public
     cd ../vc-job-scraper-public
     git init -b main
     git config user.name "<GitHub user name>"
     git config user.email "<id>+<user name>@users.noreply.github.com"
     git add .
     git commit -m "Initial public release"
     echo "BUILD OK"
   )
   ```

   The brackets run it in a subshell, so a failure stops the block and never closes your terminal. It stops at the first command that fails: `mkdir` refuses when the new folder already exists, and `pipefail` makes a failing `git archive` (for example a wrong commit name) stop the block even though `tar` succeeds. The last line prints `BUILD OK`. If it does not, stop and read the error above. If `mkdir` said the folder already exists, it is not from this step: look at what it holds, and move it away or delete it yourself only when you are sure it is an old attempt. After any other failure, delete the new folder this step made, fix the cause and run the whole block again from the top.

   The author is set for this new repository only (no `--global`), with the GitHub noreply address (D2). Add nothing else to the folder.

   Then check, in the new folder (`cd ../vc-job-scraper-public`):

   ```
   git rev-list --count HEAD
   git status --porcelain
   git ls-tree -r --name-only HEAD
   git log -1 --format='%an <%ae> | %cn <%ce>'
   test "$(git rev-parse 'HEAD^{tree}')" = "$(git -C <path to this project> rev-parse '<cleaned commit>^{tree}')" && echo "TREES MATCH" || echo "TREES DIFFER"
   ```

   The first prints `1`. The second prints nothing. Read the third: it must list no unexpected file (no `.claude/`, no `.old-profile-words.txt`, no `output/` or `state/`). The fourth shows who made the commit: it must print the GitHub user name and the GitHub noreply address (`<id>+<user name>@users.noreply.github.com`) twice, once for the author and once for the committer, and no other address. If either side shows another address, stop and do not push: git did not use the address set above (if the `git config user.email` line is missed, git silently falls back to the global address, and no other check shows it). Correct it in the new folder only: run the two `git config` lines (name and email) again there, then `git commit --amend --reset-author --no-edit` (safe: this commit has never been pushed), and run the identity check again. The last prints `TREES MATCH`: the new commit holds exactly the files of the cleaned commit. On `TREES DIFFER`, stop and do not push: something was left out, added or changed on the way (for example a tracked file that a `.gitignore` rule skipped). Delete the new folder and start step 3 again.

   Then run the tests in the new folder with a fresh virtual environment, not the one of this project:

   ```
   python3.12 -m venv .venv
   .venv/bin/python -m pip install -r requirements-dev.txt
   cp <path to this project>/.old-profile-words.txt .
   git status --porcelain
   .venv/bin/python -m pytest -q -rs
   rm .old-profile-words.txt
   ```

   The list is git-ignored, so `git status --porcelain` must still print nothing after the copy. The pytest run must pass with no skip (a skip means the old-profile check did not run). Delete the copied list as soon as the run ends.
4. Keep a backup of this repository, outside it, from this project's root: `git bundle create <outside path>/vc-job-scraper-history.bundle --all`. It holds the old words, so it stays on this machine and is never pushed or uploaded.
5. Push only when the PM approves it at that time. Push to a new, empty GitHub repository that never held the old history, from the new folder, with an explicit refspec:

   ```
   git remote add origin <url of the new, empty repository>
   git push origin main:main
   ```

   Never use `--all`, `--mirror` or `--tags`.

Nothing here is run until the release. Until then the normal history stays as it is.
