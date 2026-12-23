# Plan

Phase: MVP. Goal: a public repository that other people can fork, set up for
their own search, and run on their own machine or on GitHub.

## Open decisions (PM)

- None.

Decided on 2026-12-15 (see `docs/status.md`):

- D9. The old profile's words are kept only in a git-ignored local word list; the check over tracked files reads it and skips when it is absent, and the release steps run it with the list present (M1-12 reviewer R3).

Decided on 2026-12-11 (see `docs/status.md`):

- D8. The public repository starts from fresh git history (one first commit of the cleaned tree), so the old personal search profile is not published. The history is replaced only at release, with the PM's approval to push at that time.

Decided on 2026-12-09 (see `docs/status.md`):

- D1a. Copyright holder for the `LICENSE` file: Thamzy265.
- D7. The shipped example settings switch to a neutral profile (done in M1-3).

Decided on 2026-12-06 (see `docs/status.md`):

- D1. Licence: MIT.
- D2. Commits use a GitHub noreply address, set for this project only.
- D3. Settings layout: option A, an optional private override file (`config.local.yaml`, `companies.local.yaml`).
- D4. Team files are published with the repository.
- D5. The baseline work goes through the gates.
- D6. The M1 deck is approved.

## M0 — Baseline

- [x] M0-1 Baseline changes: crash fix for empty fields, `positions` list with `--positions` and `POSITIONS`, Dockerfile, README hosting section, removal of personal wording. Size: small.

## M1 — Safe to publish

Every item: size small (one module, no new data store, integration, trust boundary or personal data).

- [x] M1-1 Licence file (MIT), holder Thamzy265 (D1a).
  - A `LICENSE` file with the chosen licence text, the year and the holder name.
  - The README names the licence.
- [x] M1-2 Daily workflow is opt-in.
  - The scheduled run does nothing unless the repository variable `DAILY_SCAN` is `true`.
  - The manual "Run workflow" button always works.
  - The README says how to turn the daily run on.
  - Two runs cannot overlap, a run stops after 20 minutes, and the push step takes in new commits first (reviewer D3).
  - Actions are pinned to commit ids, the repository token is given to the push step only, and Dependabot watches actions and packages (reviewer S2).
- [x] M1-3 Private settings do not clash with updates. Option A (D3).
  - A user can keep their own positions, locations and companies without editing a tracked file.
  - A user on GitHub Actions can still commit their settings in their fork.
  - With no private settings, the tool runs with the shipped defaults.
  - The shipped `config.yaml` and `companies.yaml` are a neutral example profile, not one person's job search (D7).
  - A setting written as one value where a list is expected (`backers`, `slugs`, `exclude_titles` and the location lists) is read as a list of one, never letter by letter (reviewer C6).
- [x] M1-4 An empty job-board account is not a match.
  - During discovery, a board with 0 roles is skipped and the search continues.
  - A company with no board that has roles is listed as "not found".
  - A company pinned with `ats` and `slug` is accepted even with 0 roles.
  - Discovery stops at the first temporary failure and does not call the remaining guesses; Lever does not call its second host after the first has failed (M1-7 reviewer R2).
- [x] M1-5 Report links are web links only.
  - A job whose URL does not start with `http://` or `https://` (after trimming surrounding spaces, tabs and line breaks) is shown without a link.
  - Ordinary job links still open in a new tab.
- [x] M1-6 The "seen" history is saved after the reports.
  - If writing a report fails, no role is recorded as seen.
  - After a successful run, the next run marks nothing as new.
  - Reviewer C2 (Medium) — owner: developer — due 2026-12-13: a run with `--all` does not change the "seen" history; a run with `--company` records only that company's matching roles. Test: an `--all` run, then a normal run, still marks the matching roles as new.
  - The state files are written to a temporary file and moved into place; a damaged state file gives a warning and a fresh start, not a crash (reviewer C5).
- [x] M1-7 A temporary failure never moves a company to another board. Reviewer C1 (Medium) — owner: developer — due 2026-12-13.
  - "Board not found" (HTTP 404, 400, 410) and "request failed" (5xx, 429 after retries, network error, unreadable reply) are told apart.
  - When a saved or pinned board fails, the company is listed under problems as a temporary error, the saved board is kept, and no other job system is tried.
  - The end-of-run message gives the real reason, not "no public board found", for a temporary error.
  - Test: a saved board returns 503 → the saved board is unchanged and no other job system is called.
- [x] M1-8 The CSV is safe to open in a spreadsheet (reviewer S1).
  - A text cell that starts with `=`, `+`, `-`, `@`, a tab or a carriage return, is written with a leading single quote; where one of these follows a `;`, `,` or line break (optional spaces between), a single quote goes straight after that separator. Test: split the written file the way a `;` or `,` spreadsheet does; no cell starts with a formula character (reviewer R1).
  - A `url` that is a real web link (`http://` or `https://`) keeps working: it gets no leading quote, and only a `;` or `,` directly before a formula character is percent-encoded. Any other `url` is treated like the other text cells (lead decision on tester F1).
  - One test per character.
- [x] M1-9 The README and `.gitignore` match what the tool does (reviewer R1, D2).
  - "Choosing your positions" explains `min_score` and the location filter.
  - The end-of-run list gives each problem company its own reason: not found, pinned board not found, unexpected reply, or temporary error; the temporary-error heading does not say "saved boards kept" when nothing was saved (M1-7 reviewer R1).
  - Companies with only an empty board are listed in the end-of-run summary with the board's `ats:slug` (M1-4 reviewer note 3; M1-4 reviewer R3 and QA M4-1: until then the README line "listed at the end of the run with that board named" is ahead of the code, so this item must make it true).
  - `output/` and `state/` are git-ignored for local users; the workflow still commits them. The workflow's `git add` of a git-ignored path fails, so it must use `git add -f` for the four named files once they are ignored (M1-2 tester note 4).
  - `state/*.tmp` and `state/*.damaged` are git-ignored, and the workflow adds `state/seen.json` and `state/ats_cache.json` by name, not the directory (M1-6 reviewer R5).
  - An `--all` run does not print "N new" as if those roles were recorded (M1-6 developer and QA note).
  - The Docker image runs as a non-root user, and the README commands create `output/` and `state/` first.
  - The Docker base image is pinned to a patch version or digest, and Dependabot watches it (a `docker` entry) (M1-11 reviewer).
  - The workflow's commit email is GitHub's documented bot address, and `CLAUDE.md` says `docs/index.html` is written by the daily workflow only where `DAILY_SCAN` is set (M1-2 reviewer notes).
  - Per-company notes and the "No positions set" message name the user's own settings file ("your companies file", or the file given with `--config`), not `companies.yaml` or `config.local.yaml`; update the tests that assert the old text (M1-3 reviewer N1, N3).
  - Settings wording from M1-3 QA: the shipped `stack` list drops role words (`mobile`, `full stack`) and ambiguous ones (`go`, `rest`) or explains them; a "not valid YAML" error hints at tabs when the line has one; README Option 2 step 2 says a public fork shows committed settings; the Docker folder error says to delete the folder and use `--mount`, and the README's "owned by root" is said to apply to Linux (M1-3 QA M1–M4, I1).
  - README Option 2 says a rule that requires pull requests, status checks or signed commits blocks the workflow's push (not "branch protection or a ruleset" in general), explains those two terms in a few words and says what to do when the push is blocked; the "rounded up to a minute" sentence is confirmed against GitHub's billing page or removed (M1-2 reviewer N4, QA Q6).
  - README Option 2 says how to tell the daily run is on, names the "Enable workflow" button, and says "Run workflow" opens a small panel with a second green button (M1-2 QA Q6).
  - README "Updating the pinned packages" says `scripts/lock.py` needs Python 3.12 (for example `python3.12` or the virtual environment), and the Dependabot steps give the fresh-venv command, say to push any lock change back to the Dependabot branch, to merge as is when nothing changes, and that Dependabot must be turned on in a fork (M1-11 QA Q-1, Q-2).
  - Cleanup, if cheap: the publish step's "Skipping ..." line is a workflow warning (`::warning::`) so a skipped file shows on the run page (M1-2 QA Q5); the test helpers shared by the two workflow test files move to `tests/conftest.py` (M1-2 reviewer).
- [x] M1-10 The report page meets basic accessibility (QA F1, F2, F3 — Major).
  - UI spec: `docs/ui/report-accessibility.md` (approved by the PM on 2026-12-07).
  - The "Posted" column sorts by date (reviewer C3).
  - Column headers can be reached with the keyboard, sort with Enter or Space, and announce the sort direction.
  - The search box has an accessible name, and no header cell is empty.
  - The search box border has a contrast of at least 3:1 in light and dark.
- [x] M1-11 The daily workflow installs pinned, hashed packages. Reviewer S1 (Low) — owner: developer — due before publication.
  - The workflow installs from a file that pins every package, including the ones pulled in by others, with hashes (`pip install --require-hashes`).
  - `pytest` is not installed by the workflow; it moves to a development requirements file, and the README and `CLAUDE.md` check command still work.
  - Dependabot's pip updates cover the pinned file.
  - The pinned file is produced without installing a new tool on the PM's machine.
- [x] M1-12 No trace of the old personal search profile in the published tree (D8). Done after M1-11 and M1-9, as it touches the same tests and docs.
  - The old profile's words are replaced with neutral examples in test fixtures, `docs/status.md` and `docs/qa/` (the status log keeps every entry; only the example words change).
  - A check over every tracked file finds none of the old profile's words; the suite still passes.
  - The release steps (`docs/release.md`) say how the fresh history is made (a new repository in a new folder, built from the cleaned tree with one commit) and keep the old history in a local `git bundle` backup that is never pushed.
  - Screenshots under `docs/qa/*/screens/` that show the old profile are removed from the tracked tree, with a note in `docs/qa/`; the originals stay in git-ignored `qa-artifacts/` (reviewer R1).

- [x] M1-13 The last traces of the old search profile are gone (feature security review P1 Medium, P4 Low) — owner: developer — due before publication.
  - Test examples and QA notes use neutral wording, and the QA notes say no more about the old profile than `docs/qa/M1.md` promises.
  - Screenshots of results ranked by the old settings are removed from the tracked tree; the originals stay in git-ignored `qa-artifacts/`.
  - The old-profile check passes with the completed local word list, with no skip, and the suite passes.
- [x] M1-14 The scan is safe against bad replies, and the README is right about privacy (feature security review P2, S1, C1 Medium; S2 to S5, P3, P5, C2 to C6 Low) — owner: developer — due before publication.
  - S1: the pinned `urllib3` and `PyYAML` have no known advisory that a newer release fixes; the lock is made with `scripts/lock.py`.
  - C1: one advert with broken text does not stop the run; every other role is still in both reports.
  - P2, P5: the README says that GitHub Pages sites are public even from a private repository, that a fork of a public repository is public, how to keep a search private, and that company names are sent to the job boards.
  - S2, S3: a redirect to another host or away from `https` is refused, no saved login from `.netrc` is sent, and reply size and total time per request are limited; cleaning a long description takes time in proportion to its length.
  - S4, S5: control characters in job text do not reach the console, and a formula start after a tab is made safe in the CSV.
  - P3: a job link does not send the report's address to the job board, and the report asks search engines not to index it.
  - C2: when no board can be read because of errors, the last good report is kept and the run exits with an error.
  - C3: with the shipped settings, "Remote - Brazil" and "Sydney, New South Wales, Australia" are left out; a plain "Remote", "Remote (UK)" and "London or New York" are kept.
  - C4: a missing settings key is reported at the start, before the scan. C5: accented letters in a company name are converted, not dropped. C6: Greenhouse "Posted" shows the first publication date when the board gives one.

## M2 — Works outside the UK (not started)

- Salary detection for `$` and `€`; documented location setup for other countries.
- Check that a guessed board belongs to the named company.
- More job systems (SmartRecruiters, Recruitee, Teamtailor, Personio).

## M3 — Nice to have (not started)

- Notifications for new roles (email, Slack or Telegram).
- A test workflow on push and pull request; `pytest` in a dev requirements file.
- `docker-compose.yml` with a built-in schedule.
- A report screenshot in the README and a contributing note.
- QA notes from the baseline check (all Minor): at 320 px wide the table scrolls sideways (F4); in Docker the "Report:" line shows the container path (F5); `--company` with no match exits 0 (F6); the README does not say that `--company` and `--all` overwrite the report, or that macOS needs `python3` outside the virtual environment (F7); the per-company line shows the raw role count, which reads as roles kept (F8).
- Reviewer notes from M1-6: state files are not fsynced before the move, so a power cut can leave an empty file (it then gives the warning and a fresh start); a saved board entry with an unknown job system gives "unexpected reply" on every run and is never rediscovered.
- Tester note from M1-6: a failed write of `state/ats_cache.json` (for example a full disk) stops the run after scraping and no report is written; consider a warning instead.
- Tester notes from M1-4 (accepted limits): a saved board that is gone (404) stays in the saved-boards file when the new search finds only an empty board, costing one extra call per run; an empty Lever account on the main host hides a Lever account with roles on the EU host under the same name, and pinning `ats: lever` does not get around it.
- Reviewer note from M1-7 (Low): an unreadable successful reply fails on the first try, while a server error gets three attempts (R3).
- Reviewer notes from the baseline review (all Low): the same role in two locations shows twice (C4); salary detection picks up funding amounts (C7); the ✓ ✗ ★ marks fail on a Windows redirect (C8); an extreme date or salary number drops the whole company (C9); `strip_html` and double-counted stack words (C10); the Dockerfile repeats the dependency list instead of using `requirements.txt` (D1).
- Open findings of the M1 feature review, left out of v0.1.0 by the PM (2026-12-23), all Low or Info; proposed as one item after the release:
  - N1 (privacy): the README says that removing settings from a public fork later does not remove them from git history.
  - N3: both reports are written to a temporary file and moved into place, so a full disk cannot destroy the last good one.
  - N4: a company with a `slug` but no `ats`, or the reverse, gives a settings error.
  - N5: a malformed entry in `state/ats_cache.json` is dropped and the board is searched for again.
  - N6: `scripts/lock.py` resolves with `--only-binary=:all:`, like the workflow and Docker.
  - I7: README step 8 says that Pages from `docs/` publishes all documents in it. I8: a short `SECURITY.md`. I5, I6: comment and wording clean-up around the location rule.

## Later

- Display quirks from odd advert data (I1 a yes/no value shown as Posted, I2 odd salary ranges, I3 `createdAt` -1 or 0 shows 1969 or 1970) — display only, the role is still listed — trigger: 1 or more user reports of a wrong Posted or Salary cell — noted 2026-12-22 by reviewer (M1 feature review)
- Home-location score bonus should use the location filter's matching (I4) — score only — trigger: 1 or more user reports of a role scored wrongly for its place — noted 2026-12-22 by reviewer (M1 feature review)
- A run where every company is only "not found" writes an empty report and exits 0 (QA M1-14 note 2) — a settings mistake, not an error by the C2 rule — trigger: 1 or more user reports of an empty published report after a settings mistake — noted 2026-12-22 by reviewer (M1 feature review)
- Stack words that are also ordinary English (`react`, `swift`, `rust`, `ruby`, `java`, `node`) score on ordinary text; match them only in a technical context or explain them in `config.yaml` — six strict xfails in `tests/test_settings_wording_edges.py` — trigger: 1 or more user reports of a role scored up by an ordinary word — noted 2026-12-14 by tester (M1-9 T3)
- Warn about unknown top-level keys in settings files — a misspelt key is ignored and the shipped value stays — trigger: 1 or more user reports of a misspelt settings key being silently ignored — noted 2026-12-10 by reviewer (M1-3)
- Space out requests to one job system so a full scan does not trip Workable's rate limit — a throttled company shows as a temporary error and a second run resolves it — trigger: a daily run reports temporary errors for the same job system three days running — noted 2026-12-07 by QA (M4-3)
- Prune old entries from `state/seen.json` — the file is small today — trigger: `seen.json` > 1 MB — noted 2026-12-06 by lead
