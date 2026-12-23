# Status log

Newest entry first.

## 2026-12-23 — Milestone 1 — PM: release without M1-15; release prepared
- Changed: release notes, version proposal (v0.1.0) and rollback plan in `docs/releases/v0.1.0.md`. The open findings are listed in the plan under M3 and, where a user can notice them, in the release notes. All 18 screenshots checked by eye by the lead: stand-in or public data only.
- Gates: all M1 items passed every gate · feature security review approve with notes · release: waiting for the PM's approval to push
- Open findings: N1, N3, N4, N5, N6 (Low), I1 to I8 (Info).
- Decisions: Risk accepted by PM (2026-12-23): accepted: releasing with these findings open — scope: v0.1.0, findings N1, N3, N4, N6 and I8 (no `SECURITY.md`) — expiry/review: none — PM said: "Release without them" (answer to "Shall I add a small item, M1-15, for the four fixes plus a SECURITY.md, before the release?"). The lead reads this as the scope of the release, not as approval of the push, the repository name or the tag, which the PM has not seen yet.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: the push needs the PM's approval.

## 2026-12-22 — Milestone 1 — feature security review re-run: approve with notes; local `.venv` updated
- Changed: reviewer (`Mode: feature`, `c216b76..main` at bf1382f and the full tree, xhigh): approve with notes. All 16 earlier findings are fixed on `main`, each with evidence against the code before the fixes. Nothing Critical, High or Medium. Suite 3750 passed, 10 xfailed, no skips, also on the locked packages. The reviewer was stopped once by an app restart and resumed; nothing was lost. The local `.venv` is now on urllib3 2.8.1, PyYAML 6.0.5, requests 2.34.2 (approved 2026-12-22); lead's run on it: 3750 passed, 10 xfailed, no skips. Three Later lines added from the reviewer's proposals (I1 to I4, QA note 2).
- Gates: feature security review approve with notes · release: waiting for the PM's decision on N1, N3, N4, N6 and I8, then release approval
- Open findings: Low: N1 the README does not say that removing settings from a public fork later does not remove them from git history; N3 the two reports are written straight over the old files, so a full disk can leave a cut report; N4 a `slug` without `ats` in `companies.yaml` is ignored with no message; N5 a malformed saved-board entry fails every run (joins the M3 note); N6 `scripts/lock.py` does not ask for wheels only, unlike the workflow and Docker. Info: I7 GitHub Pages from `docs/` publishes all team docs, not just the report; I8 no `SECURITY.md`. I5, I6 are wording fixes for the next edit of that code.
- Decisions: lead — proposes to the PM a small item M1-15 (N1, N3, N4, N6, I7 wording) before the release; I8 is the PM's decision.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-22 — Milestone 1 — PM approves updating the local `.venv`
- Changed: approval recorded under "Approved tools" in CLAUDE.md. The update (`.venv/bin/pip install -r requirements-dev.txt`, which brings urllib3 2.8.0 → 2.8.1 and PyYAML 6.0.4 → 6.0.5 in the project's own `.venv` only) runs after the feature security review finishes, as that review uses `.venv` now.
- Gates: feature security review re-run open · release waiting
- Open findings: none new.
- Decisions: PM (2026-12-22): "Yes, update it" — to the lead's question "May I update the project's own .venv to the locked package versions?".
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-22 — M1-14 Safe against bad replies, README right about privacy — merged into local main
- Changed: `git merge --no-ff fix/security-review` into local `main` as 91fc52c; the tree on `main` equals the branch. Lead's run on `main`, with the local word list present: 3750 passed, 10 xfailed, no skips. M1-14 ticked in `docs/PLAN.md`. Nothing pushed or tagged.
- Gates: developer pass · tester pass · reviewer approve · QA pass · PM merge approved (2026-12-16) and done
- Open findings: Info only (I1 to I6, QA's two notes), for a later item. The local `.venv` still has urllib3 2.8.0 and PyYAML 6.0.4, below the new minimums; updating it needs the PM's approval.
- Decisions: PM (2026-12-16): "merge M1-14 once all the checks pass" — used for this merge.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-22 — M1-14 Safe against bad replies, README right about privacy — reviewer approves N1 and N2, QA pass
- Changed: reviewer narrow re-check of 8897f44..adf3a14: approve, 0 findings; the new tests fail on the old code (33) and pass now. QA: 10 of 10 criteria pass, all automated, evidence in `docs/qa/M1.md` (section "M1-14") with 3 screenshots (495c033). QA ran the real `scraper.py` against stand-in boards with a fake `.netrc`, and ran the same cases on `main` as a control: there a broken advert lost the company, a redirect sent the login, a 200,000-character description took 28.6 s, and a failed run replaced the report; on this branch none of that happens. The lock matches a fresh `scripts/lock.py` run. The real GoCardless run exits 0.
- Gates: developer pass · tester pass · reviewer approve · QA pass · PM merge approved in advance (2026-12-16), condition met
- Open findings: Info only — I1 to I4 (older display and score quirks), I5 the comment says about 16 ms but a crafted advert reaches about 28 ms, I6 one README sentence could be clearer. QA notes: job links use `rel="noopener noreferrer"` rather than a `referrerpolicy` attribute (no address was sent); boards that are only "not found" still exit 0.
- Decisions: none new. The lead merges under the PM's approval of 2026-12-16.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-22 — M1-14 Safe against bad replies, README right about privacy — developer fixes N1 and N2
- Changed: N1 e8ec39b (a location is now read to 10,000 characters, so a role listed in many countries keeps its later places); N2 adf3a14 (a capital code joined to the next word by "-" or "/", as in "REMOTE OR ON-SITE", names no place). The tester's reference checks now use the new limit; no expectation changed. The developer was stopped by an app restart after both commits and resumed; nothing was lost. Lead's own run: 3750 passed, 10 xfailed, no skips. Developer's live comparison: 13 of 13 companies, 1,753 roles; no role's answer changes.
- Gates: developer pass · tester pass · reviewer check of N1 and N2 open · QA open · PM merge approved in advance, condition not met yet
- Open findings: Info I1 to I4 (older than this branch, wait for a later item). Known limits: an en dash or spaces round the slash ("IN–OFFICE", "REMOTE / OR / HYBRID") still count as naming a place, the safe side; filter time at 10,000 characters is about 16 ms per advert with the shipped settings.
- Decisions: lead — the reviewer checks N1 and N2 while QA runs, since the reviewer does not change files.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-21 — M1-14 Safe against bad replies, README right about privacy — reviewer approves with notes
- Changed: reviewer re-review of 7bb80f4..332ac17: approve with notes. R1 to R10 and T14R-1 to T14R-5 are fixed; each new test fails on the old code and passes now. The developer's changes to two tester reference checks and four R5 expectations were right. The network code is sound on urllib3 2.8.0 and 2.8.1, and a change inside urllib3 would show as an error, not pass silently. Reviewer's run: 3696 passed, 10 xfailed, no skips.
- Gates: developer open (N1, N2) · tester pass · reviewer approve with notes · QA open · PM merge approved in advance, condition not met yet (QA open)
- Open findings: Low, from this branch: N1 a role listed in many places is cut at 1,000 characters, so a listed place far down the list is missed (Lever and Ashby join all of a role's locations); N2 capital wordings such as "REMOTE OR ON-SITE" and "HYBRID / ON-SITE" are read as naming a place, and the README describes the rule wrongly. Info, older than this branch: I1 `short_date` shows a yes/no value as "True"; I2 odd salary ranges (top below 1, reversed, huge); I3 `createdAt` -1 or 0 shows 1969 or 1970; I4 the home-location score bonus does not follow the new matching rules.
- Decisions: lead — N1 and N2 are fixed before the merge, as they are regressions from this branch; the reviewer checks only that change. I1 to I4 affect display or score only and wait for a later item.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-21 — M1-14 Safe against bad replies, README right about privacy — developer fixes the tester's re-check findings
- Changed: T14R-1 6a396dc, T14R-2 d5e7f41, T14R-3 fdb290d, T14R-4 e1f0e8e, T14R-5 30addb1; each strict xfail is now a normal test. Two of the tester's reference checks were updated because they copied the old behaviour (`ref_occurrences` in `tests/test_recheck_location.py`, the T14-6 check in `tests/test_security_review_retest.py`). Rule for T14R-2: a two-letter word in capitals names a place when another word comes before it and none after it ("Remote - ON"); "Remote or Hybrid", "On site" and a lone "OR" still name none. Lead's own run: 3696 passed, 10 xfailed, no skips. Developer's live comparison: 13 of 13 companies, 1,756 roles; no role's answer changes.
- Gates: developer pass · tester pass · reviewer re-check open · QA open · PM merge approved in advance, condition not met yet
- Open findings: Info (raised by the developer): `short_date` shows a yes/no date value as "True"; a top salary between -1 and 0 shows as "£0". Both are older than this branch.
- Decisions: lead — the two Info items go to the reviewer with the rest, and are fixed only if the review asks for another round.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-21 — M1-14 Safe against bad replies, README right about privacy — tester re-check pass
- Changed: tester re-check of the review fixes: pass. 7092b77..3bf68c1 add 599 test cases in five `tests/test_recheck_*.py` files, 11 of them strict xfails for the findings. Many of the new cases fail on the code before the fixes (for example, 40,000 spaces take 20.6 s there). Breaking the new code in 39 ways: 38 caught, 1 without effect. The trimmed tests lost no case; the 9,000 dropped redirect addresses were replayed once and all stayed on the board's host. Lead's own run: 3594 passed, 21 xfailed, no skips.
- Gates: developer open (small fixes) · tester pass · reviewer re-check open · QA open · PM merge approved in advance, condition not met yet
- Open findings: Low: T14R-1 a letter outside a-z next to a listed abbreviation is not seen as part of the word ("Łuków" counts as `uk`), T14R-2 "Remote - ON", "Remote (IN)", "Remote, OR" are read as naming no place (older than this branch) · Info: T14R-3 an excluded phrase that overlaps itself is found only once, T14R-4 a yes/no value is read as a date or salary, T14R-5 a negative salary is shown.
- Decisions: lead — the developer fixes all five now, as they are small. Then the reviewer re-checks and QA runs.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-18 — M1-14 Safe against bad replies, README right about privacy — developer fixes the review findings
- Changed: 8aac6f2..7120333 (12 commits): R1 c7b0ff9, R2 and R10 52fd57e, R3 11ee423, R4 dc35bd2, R5 74e118c, R6 36c181e, R7 77e4aca, R8 4765b8d, R9 f8db71c; slow tests trimmed (9e8a649); one flaky test repaired (8aac6f2); README layout (7120333). The location is no longer split; only its first 1,000 characters are read. Each connect attempt now gets only what is left of the 60 s limit. `requirements.txt` asks for the locked versions as minimums (requests 2.34.2, PyYAML 6.0.5, urllib3 2.8.1). Lead's own run: 2999 passed, 10 xfailed, no skips, 106 s; the lead's R1, R2 and R3 cases now give the right answer at once. Developer's live comparison: 13 of 13 companies, 1,769 roles; old and new filter keep the same 374 roles, and no role's answer changes.
- Gates: developer pass · tester re-check open · reviewer re-check open · QA open · PM merge approved in advance, condition not met yet
- Open findings: none known. Changes of behaviour: after a reply that is too big, the board search stops and the company is reported as an error (R5); a location cut at 1,000 characters never gets the plain-"Remote" fallback.
- Decisions: lead — both changes of behaviour are accepted as the safer side; they affect only broken or abusive adverts.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-17 — M1-14 Safe against bad replies, README right about privacy — reviewer blocks
- Changed: reviewer report on 7bb80f4: block, 10 findings. The 13 earlier findings are closed; the network code, the pins and the README privacy text hold up. The lead reproduced R1 (a location of 20,000 spaces takes 4.9 s, and the time grows with the square of the length), R2 and R3.
- Gates: developer open (fixes) · tester pass, re-check after the fixes · reviewer block · QA open · PM merge approved in advance, condition not met yet
- Open findings: R1 (Medium) one advert with a very long location can stall the scan · R2 (Medium) a listed place with "and", "or", "/" or "|" in its name ("tyne and wear") never matches · Low: R3 a remote role whose only words are excluded ("Hybrid") is kept, R4 some wordings that name no place are dropped, R5 a wrong board can be saved after a reply that is too big, R6 an impossible date or salary number drops the company, R7 the comment on the time limit leaves out slow connections, R8 an existing local install keeps the old packages, R9 the README does not mention a tab before a formula · Info: R10 (was T14-11) the order of the exclude list can change the answer. R1, R2 and R3 came in with this branch.
- Decisions: lead — all ten are fixed now, none deferred. Developer goes to `opus` at high effort after the second failed round. Accepted as they are: following redirects inside one host, and the reliance on a `urllib3` internal that a test guards.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-16 — M1-14 Safe against bad replies, README right about privacy — tester pass, PM approves the merge in advance
- Changed: tester re-test: pass. T14-1 to T14-7, T14-9 and T14-10 fixed; 12,000 random redirect addresses never reached another host. 135 test cases added in `tests/test_security_review_retest.py`, and two weak tests repaired (718b34e..c529278). The suite also passes with the pinned packages and with the lowest versions that `requirements.txt` allows (2981 passed, 11 xfailed). Breaking the new code in 26 ways: all caught but one, which has no effect. Lead's own run: the same result, no skips.
- Gates: developer pass · tester pass · reviewer open · QA open · PM merge approved in advance, on condition that every gate passes
- Open findings: T14-11 (Info) the location answer can depend on the order of the exclude list when two excluded phrases overlap — goes to the developer with the reviewer's findings.
- Decisions: PM (2026-12-16): "merge M1-14 once all the checks pass". The lead reads this as: merge into local `main` when tester, reviewer and QA have passed and no finding of Medium or higher is open. It does not cover a push, a tag or the release.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-16 — M1-14 Safe against bad replies, README right about privacy — developer fixes the tester's findings
- Changed: c07012a..76e9116: T14-1 131f9bb, T14-2 76e9116, T14-3 caf5314, T14-4 f5e4502, T14-5 8743f53, T14-6 0c27ffe, T14-7 290dec6, T14-9 c07012a, T14-10 fb6c9c1; `great britain` added (3a875f5); one redundant override removed (83e196b). The 25 expected failures now pass as normal tests, with no expectation changed. Lead's own run: 2847 passed, 10 xfailed, no skips. Developer's full scan with the shipped settings: 13 of 13 companies found, no refusals or time-outs.
- Design of T14-2: every read of a reply checks one deadline for the whole request, so slow headers are cut off too. No timers or extra threads.
- Gates: developer pass · tester re-test open · reviewer open · QA open · PM merge waiting
- Open findings: the tester's own slow-header test cannot fail, as its helper switches off waiting (for the tester to fix). Known limits: a name lookup (DNS) cannot be timed; a board that fails just inside the limit three times can hold one worker for about 3 minutes; through a SOCKS proxy only the normal time-outs apply.
- Decisions: lead — the 3-minute worst case is acceptable: eight workers run side by side, and the GitHub run stops after 20 minutes.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-16 — M1-14 Safe against bad replies, README right about privacy — tester finds defects
- Changed: 336d31a adds 303 test cases, 25 of them strict xfails that show the findings. The lead reproduced T14-1. Breaking the new code in 43 ways: 39 caught, 4 without effect. With the pinned `urllib3` 2.8.1 and `PyYAML` 6.0.5 in a scratch environment the suite passes too (2735 passed, 35 xfailed).
- Gates: developer open (fixes) · tester fail, re-test after the fixes · reviewer open · QA open · PM merge waiting
- Open findings: T14-1 (Medium) a crafted redirect passes the host check · T14-2 (Medium) the total time limit does not cover slow reply headers · Low: T14-3 a reply that breaks off is no longer retried, T14-4 a reply that is too big is reported as a redirect and the last report is then not kept (was L5), T14-5 a giant number code in one advert drops the company, T14-6 an included phrase that contains an excluded word never matches, T14-10 a malformed redirect address gives the wrong message · Info: T14-7 text-direction characters reach the console, T14-9 odd date formats are accepted.
- Decisions: lead — all of them are fixed now, and `great britain` joins the shipped locations. The developer runs one effort level higher after the failed round.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-16 — M1-14 Safe against bad replies, README right about privacy — developer hand-off
- Changed: branch `fix/security-review` (S1 7d2d373, C1 616333d, S5 a45b26e, P3 e7e4fef, S4 3798fd0, S3 5f6b4a0, S2 and S3 d740c2e, C2 dcfbcdb, C3 8400136, C4 5daeca9, C5 fbda64b, C6 ec3f731, P2 and P5 72a57cb). Lead's check found four points, fixed after `main` was merged in: L1 "Fully Remote", "Remote only", "Work from home" and similar were dropped (5cc02bf); L2 `northern ireland` added to the shipped locations (5f97411); L3 no test-only path around the safe session (973c26d); L4 a refused redirect no longer ends the search for a company's board (72f56c9). Lead's own run: 2457 passed, 10 xfailed, no skips.
- Developer's comparison on live data, shipped settings: the same 13 of 13 companies and 1,765 roles are found before and after. The location filter keeps 366 roles instead of 434; the 68 dropped ones all name a place that is not on the list (for example "Tokyo, Japan"). Limits per request: 64 MB after unpacking, 60 seconds, 5 redirects inside the same host.
- Gates: developer pass · tester open · reviewer open · QA open · PM merge waiting
- Open findings: L5, for the tester to confirm: a reply that is too big during the board search looks to be reported as a redirect. Known limits: a remote wording the tool does not know counts as a place, so the role is left out; the time limit can be passed by up to 20 seconds. The local virtual environment still has the older `urllib3` and `PyYAML`.
- Decisions: none new.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-16 — M1-13 The last traces of the old search profile are gone — merged into `main`
- Changed: merged into local `main` (f550ae6, the tree equals the branch); M1-13 ticked. Lead's run on `main` with the list in the root: 2185 passed, 10 xfailed, no skips. Not pushed. M1-14: the developer handed off `fix/security-review` (13 commits, 72a57cb); all 13 findings have a commit.
- Gates: M1-13: developer pass · tester pass · reviewer approve with notes (note fixed) · QA pass · PM merge approved. M1-14: developer handed off, lead check in progress · tester, reviewer, QA open · PM merge waiting
- Open findings: M1-13 none.
- Decisions: PM (2026-12-16) approved the local merge of M1-13: "Yes, merge it".
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-16 — M1-13 The last traces of the old search profile are gone — QA pass, merge approval asked
- Changed: QA at 8ce53f2 (evidence 79a2dbe, `docs/qa/M1.md` section M1-13): 3 of 3 criteria pass. Full suite in a scratch copy with the list in the root: 2185 passed, 10 xfailed, no skips. A planted word made the check fail with file and line, without printing the word. All 15 remaining screenshots opened; the 8 originals removed at M1-13 are kept locally. Real GoCardless run fine. No video: no new user flow. PM check steps: nothing.
- Gates: developer pass · tester pass · reviewer approve with notes (note fixed) · QA pass · PM merge waiting
- Open findings: Info only: older entries of this log mention screenshots that were removed later — left as dated history. Not checked: how the pages look on GitHub itself.
- Decisions: none new. Route asked for: local `git merge --no-ff` into `main`, no push.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: the PM's merge approval.

## 2026-12-16 — M1-13 The last traces of the old search profile are gone — reviewer approves with notes
- Changed: reviewer re-check (e4d9d65..e9eaee7): approve with notes. R1 to R8 fixed, P1 and P4 closed, all three criteria met; the Ashby tests fail when that code is broken. Reviewer's run in a scratch copy with the list in the root: 2185 passed, 10 xfailed, no skips. Lead: R9 (Low, one table cell in `docs/qa/M1.md`) fixed.
- Gates: developer pass · tester pass · reviewer approve with notes (note fixed) · QA open · PM merge waiting
- Open findings: none. Not checked: how the pages look on GitHub itself.
- Decisions: none new.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-16 — M1-13 The last traces of the old search profile are gone — PM decision on R2
- Changed: wording in `docs/qa/M1.md` and one older line of this log replaced with placeholders (R2). Results, counts and commands in the evidence are unchanged.
- Gates: developer pass · tester pass · reviewer re-check open · QA open · PM merge waiting
- Open findings: none known; R1 to R8 fixed, for the reviewer to confirm.
- Decisions: PM (2026-12-16) on R2: "Replace grouped names".
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-16 — M1-13 The last traces of the old search profile are gone — tester passes the review fixes
- Changed: tester re-check at f675d19: pass, no new findings, no tests added. Every test that uses the new example title still fails when the behaviour behind it is broken, and so do the new Ashby tests. Screenshot counts and references agree (44 checked, 29 removed, 15 kept). Full suite in a scratch copy with the list in the root: 2185 passed, 10 xfailed, no skips; that copy of the list is deleted.
- Gates: developer pass · tester pass · reviewer re-check open, after R2 is settled · QA open · PM merge waiting
- Open findings: R2 (Low) waits for the PM's answer.
- Decisions: none new.
- Blockers: Developer none · Tester none · Reviewer: R2 needs the PM's answer before the re-check · QA none · Marketer none · Lead none.

## 2026-12-16 — M1-13 The last traces of the old search profile are gone — developer fixes the review findings
- Changed: 3761acb (R1, R5: six more screenshots removed, originals kept locally and compared; 15 remain), 394710d (R4), bc91419 (R6), b923e82 (R7: one test fixture made coherent, no assertion loosened), 50e5bd8 (R8: an Ashby description reaches the score, with the fallback; each test fails when that code is broken). Lead: one image reference in this log updated. Lead's own run: 2181 passed, 4 skipped (they need the list in the root), 10 xfailed.
- Gates: developer pass · tester re-check open · reviewer re-check open, after R2 is settled · QA open · PM merge waiting
- Open findings: R2 (Low) waits for the PM's answer · all others fixed, for the reviewer to confirm.
- Decisions: none new.
- Blockers: Developer none · Tester none · Reviewer: R2 needs the PM's answer before the re-check · QA none · Marketer none · Lead none.

## 2026-12-16 — M1-13 The last traces of the old search profile are gone — reviewer blocks
- Changed: reviewer (`Mode: branch`, 24704a2..e4d9d65): block, because the second criterion is not fully met. P1 is fixed; P4 is partly fixed. The reviewer's run in a scratch copy with the list in the root: 2181 passed, 10 xfailed, no skips. Lead: two older lines of this log shortened (R3).
- Gates: developer open (R1, R4 to R8) · tester pass, re-check after the fixes · reviewer block · QA open · PM merge waiting
- Open findings: R1 (Low, blocks) more screenshots to remove · R2 (Low) wording in `docs/qa/M1.md`, waits for the PM's answer · R4, R5 (Low) two QA notes no longer match what was recorded or changed · R6, R7 (cleanup) · R8 (Low, older) no test that an Ashby description reaches the score.
- Decisions: lead — R1 and R4 to R8 are fixed on this branch, R8 included, as its sister tests are here. The developer runs one effort level higher after the failed round.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-16 — M1-13 The last traces of the old search profile are gone — tester pass
- Changed: tester: pass. No test lost strength through its new example words, and the old-profile check found every entry of the completed local list in every form tried. fc877b0 adds two tests for an older gap: nothing checked that the description text of a Lever or Workable advert reaches the score. In a scratch copy with the list in the root the 4 skipped tests pass too: 2179 passed, 10 xfailed, no skips (before the two new tests). Lead: two outdated screenshot counts in `docs/qa/M1.md` corrected (F1 Minor, F2 Info).
- Gates: developer pass · tester pass · reviewer open · QA open · PM merge waiting
- Open findings: none from the tester. One wording question is with the PM.
- Decisions: none new.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-16 — M1-13 The last traces of the old search profile are gone — developer hand-off
- Changed: branch `chore/profile-leftovers`: ee6b558 (neutral examples in tests and QA notes), 3427fb7 (two screenshots removed from the tracked tree, originals kept locally). Lead: one sentence in `docs/qa/M1.md` made neutral. Lead's own run with the local list: 2175 passed, 4 skipped, 10 xfailed; the old-profile check passes. The 4 skips are tests that need the list in the project root, which a separate worktree does not have; they must run before the merge. M1-14 is in progress on `fix/security-review`.
- Gates: developer pass · tester open · reviewer open · QA open · PM merge waiting
- Open findings: P1 and P4 fixed, for the reviewer to confirm. One wording question is with the PM.
- Decisions: none new.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-16 — Milestone 1 — feature security review: block
- Changed: reviewer (`Mode: feature`, `c216b76..main` at 21b8d22 and the full tree): block. 16 findings, none Critical or High. Lead checked P1, P2, S1 and C1 against the files and agrees. The local word list was completed. Two plan items added: M1-13 (P1, P4) and M1-14 (all others). Both are small: no new data, integration or trust boundary.
- Gates: feature security review block · M1-13 and M1-14: developer open · tester open · reviewer open · QA open · PM merge waiting · release waiting
- Open findings: Medium: P1 (wording in tests and QA notes), P2 (README privacy advice for GitHub), S1 (`urllib3` 2.8.0 and `PyYAML` 6.0.4 have published advisories), C1 (one advert with broken text stops the report). Low: S2 redirects, S3 reply size and time, S4 console text, S5 tab in the CSV, P3 link referrer and indexing, P4 QA notes and two images, P5 README wording, C2 empty report after a total failure, C3 location filter, C4 missing settings key, C5 accented names, C6 Greenhouse date.
- Decisions: lead — all 16 are fixed before release; none is skipped or deferred. The PM's instruction of 2026-12-08 covered the M1 items that existed then, so the lead asks for merge approval for M1-13 and M1-14.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-16 — Milestone 1 — report to the PM, security review started
- Changed: Milestone 1 report sent to the PM: M1-1 to M1-12 are on local `main` (merge 71f238d). On `main` after the merge: 2179 passed, 10 xfailed, no skips; real GoCardless run fine. Feature-level security review of the whole milestone started.
- Gates: all M1 items passed every gate · feature security review open · release: waiting for the review, then the PM's approval
- Open findings: none of Medium or higher. Only visible after the push: the first workflow run on GitHub, the first Dependabot pull request. Not checked: the CSV in Excel and Numbers, Docker on x86_64.
- Decisions: none new.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-16 — M1-12 No trace of the old personal search profile — QA pass, merge into `main`
- Changed: 74f3bdc (QA re-check, `docs/qa/M1.md` "M1-12 re-check"): 3 of 3 criteria pass. QA followed release steps 1 to 4 in a scratch copy, including the fresh environment install and the `git bundle` backup for the first time; step 5 (push) was not run. Real GoCardless run and report fine. Lead: wording in this log, the plan and the QA notes shortened (QA F1). Merged into local `main`; M1-12 ticked, so every Milestone 1 item is done.
- Gates: developer pass · tester pass · reviewer approve with notes (both fixed) · QA pass · PM merge: covered by the PM's instruction of 2026-12-08, "go ahead and finish the remaining M1 items"
- Open findings: F2 (Minor) the hit message says where, not what to do, and F3 (Info) the empty-list message does not mention comment lines — both left as they are, as `docs/release.md` explains it and only the PM sees them · F4, F5 (Info).
- Decisions: none new.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-16 — M1-12 No trace of the old personal search profile — developer fixes N7 and N8
- Changed: c98a32b (simpler made-up test examples), afb130e (one duplicated test removed, its extra cases kept). Mutations fail the same tests as before. Lead's own run: 2179 passed, 10 xfailed with the list (4 fewer than before, all from the removed duplicate).
- Gates: developer pass · tester pass · reviewer approve with notes (both notes fixed) · QA re-check open · PM merge: covered by the PM's instruction of 2026-12-08
- Open findings: none above Info.
- Decisions: none new.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-16 — M1-12 No trace of the old personal search profile — reviewer approves with notes
- Changed: reviewer re-check of the whole branch at f385949: approve with notes. N1 to N6 fixed, R8 a recorded limit, no bug in the new check code (8 mutations, all caught); the release steps rehearsed in zsh and bash, including the failure cases, and the suite green in the rehearsed folder with no skips. Lead: older lines of this log shortened (N7).
- Gates: developer open (N7, N8) · tester pass · reviewer approve with notes · QA re-check open · PM merge: covered by the PM's instruction of 2026-12-08
- Open findings: N7 (Low) wording in this log and in test examples — to the developer · N8 (cleanup) a duplicated test and inline imports — to the developer · not verified: the fresh environment install, the `git bundle` command and the push; the speed tests use fixed time limits, so a slow machine could fail them.
- Decisions: lead — N7 and N8 are fixed now. The reviewer agrees with the limits the lead accepted.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-16 — M1-12 No trace of the old personal search profile — developer fixes T3-1 and T3-2
- Changed: 24c041c (T3-1: any error during the scan fails the check and shows only the error type and the file's position), 3f3b8a5 (T3-2: lines are counted once), 81aeafd (known limits added to the docstring). Lead's own runs: 2183 passed, 10 xfailed with the list; 2178 passed, 5 skipped, 10 xfailed without it.
- Gates: developer pass · tester pass (its T3 tests now pass as normal tests) · reviewer re-check open · QA re-check open · PM merge: covered by the PM's instruction of 2026-12-08
- Open findings: N1 to N6 and T2-1 to T3-2 fixed, for the reviewer to confirm · Info: stopping the check by hand with Ctrl-C while using `--full-trace` can still print the local list.
- Decisions: lead — the Ctrl-C case is accepted: it needs a manual stop and a special option, on the machine that holds the list.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-16 — M1-12 No trace of the old personal search profile — tester confirms T2-1 to T2-5
- Changed: 61b9fd8 (tester: about 27 new cases; 13 mutations caught, and two that survived are caught by new tests). Tester's run: 2176 passed, 14 xfailed with the list; 2171 passed, 5 skipped, 14 xfailed without it.
- Gates: developer open (T3-1, T3-2) · tester pass for T2-1 to T2-5 · reviewer block until re-check · QA re-check open · PM merge: covered by the PM's instruction of 2026-12-08
- Open findings: T3-1 (Medium) an unexpected error during the scan prints the local list in a full traceback, on the machine that holds the list · T3-2 (Low) the scan is slow on a file with tens of thousands of hits · Info: some wrapped or joined forms of a phrase are not matched.
- Decisions: lead — T3-1 and T3-2 are fixed before the merge; the Info limits are recorded in the docstring and the matcher is not widened further.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-16 — M1-12 No trace of the old personal search profile — developer fixes T2-1 to T2-5
- Changed: 13cb923 to bb8231f (developer, on `opus`): the list reader drops a byte-order mark, fails on a list that is not UTF-8, is unreadable or is empty, and skips only when there is no list; file names and link targets are checked too; a space in an entry matches other spacing, a hyphen or an underscore, also over a line break; failure output no longer prints list content. Also fixed: tracked files that are not UTF-8 were read with letters dropped. No hit in the tracked tree under the wider matching. Lead's own run: 2164 passed, 10 xfailed with the list, plus the failure cases tried with made-up lists.
- Gates: developer pass · tester re-check open · reviewer block until re-check · QA re-check open · PM merge: covered by the PM's instruction of 2026-12-08
- Open findings: T2-1 to T2-5 fixed, for the tester to confirm · new recorded limit (Low): a phrase wrapped over two lines is missed when the second line starts with a comment or quote mark, or when its space is written as a web code; a one-off wider scan found none today.
- Decisions: lead — that limit is accepted and stays in the check's docstring.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-16 — M1-12 No trace of the old personal search profile — tester re-check
- Changed: 1cd06aa (tester: 69 new cases in `tests/test_no_old_profile_edges.py`; the developer's edits to that file are honest; 14 mutations of the matcher all caught, and two more caught after an added test). Suite, tester's run: 2118 passed, 17 xfailed with the list; 2113 passed, 5 skipped, 17 xfailed without it. The real local list is well-formed, so no result so far is affected.
- Gates: developer open · tester findings open · reviewer block until re-check · QA re-check open · PM merge: covered by the PM's instruction of 2026-12-08
- Open findings: T2-1 (High) a byte-order mark makes the first list entry dead · T2-2 (High) a list that is not UTF-8 is read as junk and the check stays green · T2-4 (Medium) tracked file names are not checked · T2-5 (Medium) an entry wrapped over two lines is missed · T2-3 (Low) one capital letter changes length when lower-cased, so its entry never matches.
- Decisions: lead — all five are fixed before the merge. A space in an entry also matches other spacing, a hyphen or an underscore, as a missed word costs more than a false alarm. A list path that exists but cannot be read as a list fails; only an absent list skips. Escalation: second failed round for the developer, so the next dispatch runs on `opus` at high effort.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-16 — M1-12 No trace of the old personal search profile — developer fixes N1 to N6
- Changed: 04a3488 (N3: account name replaced by placeholders), 8dbea74 (N6: 14 broken lines in the QA notes repaired), 8f2d68a (N5: one literal matcher for every list entry; the list was extended), 136f562 (N1: hints removed from tracked text), f428a47 (N4: the build block stops on the first failure; tree comparison added), bee62af (N2: author and committer check before the push). The developer rehearsed the build block in a scratch copy in zsh and bash: success, folder already exists, wrong commit name, missed author lines. Lead's own runs: 2034 passed, 10 xfailed with the list; 2029 passed, 5 skipped, 10 xfailed without it; 0 hits for the account name.
- Gates: developer pass · tester re-check open · reviewer block until re-check · QA re-check open · PM merge: covered by the PM's instruction of 2026-12-08
- Open findings: N1 to N6 fixed, for the reviewer to confirm · not rehearsed: the fresh environment install in release step 3.
- Decisions: none new.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-15 — M1-12 No trace of the old personal search profile — reviewer blocks again
- Changed: nothing merged. Reviewer re-check at 334c5f8: R1 to R7, Q-1 and Q-2 fixed; R8 and R9 are recorded limits (strict xfail). A rehearsal of the release steps gave one commit, the same files, no old object and a green suite with no skips. Lead: older lines of this log shortened (N1).
- Gates: developer open · tester re-check open · reviewer block (N1, N2, N3 Medium) · QA re-check open · PM merge: covered by the PM's instruction of 2026-12-08
- Open findings: N1 (Medium) some QA notes, tests and docs let a reader work out one old word · N2 (Medium) `docs/release.md` has no check of the commit author, so a private email could be published unnoticed · N3 (Medium) `docs/qa/M1.md` shows the computer's account name · N4 (Low) the release steps carry on if the new folder already exists · N5 (Low) the check silently ignores some kinds of list entry · N6 (Low) broken text in `docs/qa/M1.md` after the screenshot removal.
- Decisions: lead — all six are fixed before the merge, none deferred. N3: the name is removed, not published. N5: the check matches any entry literally, and the list was extended.
- Blockers: Developer none · Tester none · Reviewer none (N1 to N3 wait for the fixes) · QA none · Marketer none · Lead none.

## 2026-12-15 — M1-12 No trace of the old personal search profile — developer fixes QA notes
- Changed: b5c4105 (developer, `docs/release.md` only): exact commands for the new folder, author, checks, backup, remote and push (Q-1), and a fresh virtual environment for the test run in the new folder (Q-2). None of the release commands has been run. Lead's own run: 2001 passed, 11 xfailed.
- Gates: developer pass · tester pass · reviewer re-check open · QA pass with notes · PM merge: covered by the PM's instruction of 2026-12-08
- Open findings: Q-1, Q-2 fixed, for the reviewer to confirm · Q-3, Q-5 to Q-7 (Info).
- Decisions: none new.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-15 — M1-12 No trace of the old personal search profile — QA report
- Changed: QA (47e840d, `docs/qa/M1.md` "M1-12"): all 44 tracked screenshots opened; 21 that showed an old-profile word removed from the tracked tree, originals kept in git-ignored `qa-artifacts/removed-screenshots/`, and a note left in `docs/qa/M0.md` and `docs/qa/M1.md`; 23 kept. No old-profile word in tracked text or file names. Suite with the list: 2001 passed, 11 xfailed, no skips; without it the profile tests skip and name the file. `.claude/` and the list are git-ignored. Real GoCardless run works. Lead: M1-12 plan wording updated to match `docs/release.md` (QA Q-4) and R1.
- Gates: developer pass · tester pass · reviewer re-check open · QA pass with notes · PM merge: covered by the PM's instruction of 2026-12-08
- Open findings: Q-1, Q-2 (Minor) `docs/release.md` lacks exact commands for the new folder, author, remote and which Python runs the tests — to the developer · Q-3, Q-5 to Q-7 (Info).
- Decisions: none new.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-15 — M1-12 No trace of the old personal search profile — tester report and reviewer fixes
- Changed: d2eadaa (tester: 61 edge tests for the check, driven by a made-up word; no production bug); d2c440c, 76ad175 (developer: D9 — the words are read from the git-ignored local file `.old-profile-words.txt`, created on the PM's machine, and the check skips without it; hashes, salt and split-word strings removed (R2, R3); generated paths `docs/index.html`, `output/`, `state/` left out of the scan (R4); the weakened matching test is strict again, shown by a mutation (R5); `.claude/` and the word list git-ignored and `docs/release.md` rewritten: run the check with the list, check screenshots by eye, build the public repo in a new folder from `git archive`, keep a `git bundle` backup that is never pushed, push only with the PM's approval to a new empty repository with an explicit refspec (R6); placeholders in `docs/qa/M0.md` (R7); R8, R9). Suite: 2001 passed, 11 xfailed with the list; 1993 passed, 8 skipped without it.
- Gates: developer pass · tester pass (F1 Medium = reviewer R5, fixed) · reviewer re-check open · QA open (R1 screenshots) · PM merge: covered by the PM's instruction of 2026-12-08
- Open findings: R1 (High) screenshots — with QA · tester F3 (Info) 21 earlier commits hold the words — removed by the fresh history (D8) · new limit: one joined form of a word is not caught (strict xfail).
- Decisions: none new.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-15 — M1-12 No trace of the old personal search profile — PM decision on R3
- Changed: plan updated with D9.
- Gates: developer pass · tester open · reviewer block (R1, R2 High) · QA open · PM merge: covered by the PM's instruction of 2026-12-08
- Open findings: as in the entry of 2026-12-14; R3 now has a PM decision.
- Decisions: PM, 2026-12-15, word for word: "Local word list" — the choice offered was: the old profile's words live only in a git-ignored local file on the PM's machine; the in-repo check reads it and skips when it is absent; the release steps run the check with the file present. No hashes of the words stay in the tracked tree.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-14 — M1-12 No trace of the old personal search profile — reviewer blocks
- Changed: nothing yet; reviewer report received.
- Gates: developer pass · tester open · reviewer block (R1, R2 High) · QA open · PM merge: covered by the PM's instruction of 2026-12-08
- Open findings: R1 (High) screenshots under `docs/qa/*/screens/` (44 tracked PNGs) show the old profile; the text check skips images · R2 (High) two test files build the old words from two-part strings, so the profile can be read there · R3 (Medium) the salted hashes can be reversed with a dictionary in seconds — needs a PM choice · R4 (Medium) files the workflow writes (`docs/index.html`, `output/`) can hold real adverts that would turn the check red · R5 (Medium) a matching test was weakened by the substitute · R6 (Medium) `docs/release.md` is not yet safe: `.claude/` is not git-ignored and holds an old-history checkout; no explicit push refspec; no checks after the orphan is made · R7–R9 (Low).
- Decisions: lead — R1: QA finds every screenshot that shows the profile; those are removed from the tracked tree (originals kept in git-ignored `qa-artifacts/`) with a note in `docs/qa/`, since old screenshots cannot be honestly retaken. R2, R4–R9 go to the developer after the tester's run. R3 goes to the PM.
- Blockers: Developer none · Tester waiting on a permission prompt the PM must answer · Reviewer none · QA none · Marketer none · Lead: R3 needs the PM's choice.

## 2026-12-14 — M1-12 No trace of the old personal search profile — developer report
- Changed: ef59115 (developer: the old profile replaced with neutral examples in the tests, the QA notes and this log; new `tests/test_no_old_profile.py` checks every tracked text file against salted hashes of the old words, so the check does not contain them; new `docs/release.md` "Fresh history at release"). Size: small. Suite: 1949 passed, 6 xfailed. A plain text search for the old words finds nothing.
- Gates: developer pass · tester open · reviewer open · QA open (42 screenshots under `docs/qa/*/screens/` to be looked at) · PM merge: covered by the PM's instruction of 2026-12-08
- Open findings: the check matches whole words only (a word inside a longer word is not caught) · the old history still holds the words until the fresh-history step at release.
- Decisions: none new.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-14 — M1-9 README and `.gitignore` match the tool — QA re-check and local merge
- Changed: QA re-check (af97ad1, `docs/qa/M1.md` "M1-9 re-check"): in Docker, a read-only `report.html` or `jobs.csv` gives one line and exit 1 with no scan, and every file in `output/` and `state/` is unchanged; a normal Docker run scans 13 of 13 companies; Q-4 and Q-5 fixed. Merged into `main` with `--no-ff`; M1-9 ticked.
- Gates: developer pass · tester pass · reviewer approve with notes (R1–R17 fixed) · QA pass with notes · PM merge: the PM's instruction of 2026-12-08, "go ahead and finish the remaining M1 items"
- Open findings (none Medium or higher): Q-2 (Minor) NEW badges on an `--all` report kept by lead decision · Q-3, Q-6, Q-7 (Info) accepted · a failure inside `save_seen` itself still gives a traceback · not observed: the GitHub runner, Docker on x86_64 and Linux bind mounts.
- Decisions: none new.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-14 — M1-9 README and `.gitignore` match the tool — QA fixes
- Changed: ec30555 (developer: the start-up check really opens each existing output file in append mode and creates and removes a temporary file in each folder; a failed report write gives one line, exit 1, and nothing recorded as seen); 1edcb02 (README names Python 3.12 in Quick start; "a few minutes" in both places). Developer's Docker repro of Q-1: one line, exit 1, no scan, report unchanged. Suite: 1946 passed, 6 xfailed.
- Gates: developer pass · tester pass · reviewer approve with notes · QA re-check of Q-1 open · PM merge: covered by the PM's instruction of 2026-12-08
- Open findings: Q-1 fixed, to be confirmed by QA · Q-4, Q-5 fixed · a failure inside `save_seen` itself still gives a traceback (out of scope; reports are written and nothing is recorded).
- Decisions: none new.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-14 — M1-9 README and `.gitignore` match the tool — QA report
- Changed: 236d6e7, 51ad403 (developer: R14 existing output files checked before scraping, R15 fix message uses the real user and group ids, R16 shim removed, R17 "within a day or two"; suite 1942 passed, 6 xfailed). QA (7067518, cbd3028, `docs/qa/M1.md` "M1-9"): local run, `--all`, problem blocks, settings errors, `.gitignore` and privacy pass; the README Docker build pulls the pinned digest and runs as `app` (uid 1000) on arm64; the first QA run was cut off by a session end and resumed.
- Gates: developer pass · tester pass · reviewer approve with notes · QA fail on Q-1 (Minor), rest pass · PM merge: covered by the PM's instruction of 2026-12-08
- Open findings: Q-1 (Minor) on Docker Desktop for Mac a read-only `report.html` passes the start-up check (`os.access` says yes) and the run fails with a traceback after the scan · Q-2 (Minor) an `--all` report still shows NEW badges · Q-3 to Q-7 (Info).
- Decisions: lead — Q-1, Q-4 and Q-5 go back to the developer, then QA re-checks Q-1. Q-2: the NEW badges stay, as the reviewer advised (R2): a role not in the seen history is still new, the header already says nothing was recorded, and the next normal run shows the same roles as new. Q-3, Q-6, Q-7 accepted as they are.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-14 — M1-9 README and `.gitignore` match the tool — fixes confirmed by tester and reviewer
- Changed: bef5e96..5a24931 (developer: R1–R13 — README step to turn the Daily job scan on in a fork and how to tell it is on; `--all` report says filters off; a start-up check that `output/` and `state/` can be written; folder errors by file name; unreadable settings folders give one line; companies file named in notes; Dependabot docker ignore for Python minor and major; bot commit name; `python3.12 scripts/lock.py` everywhere; base image pinned to the multi-arch digest). 06aabcf (tester: 56 tests, 43 fail on the code before; developer's edits to tester files judged honest). Suite: 1939 passed, 6 xfailed.
- Gates: developer pass · tester pass · reviewer approve with notes (R1 Medium fixed; R2–R13 fixed; README GitHub claims checked against GitHub's pages) · QA open · PM merge: covered by the PM's instruction of 2026-12-08
- Open findings: R14 (Low) root-owned report files from the old image still give a traceback after the scan · R15 (Low) the folder message's `--user` and fixed `1000:1000` advice can be wrong · R16 (cleanup) the 3-argument `scrape_company` shim · R17 (Info) "after 06:17 UTC the next day" — GitHub can delay or drop scheduled runs. R13 digest to be confirmed by QA's Docker build.
- Decisions: lead — R14 to R17 fixed on this branch before QA; the developer may adjust the two tester fakes for R16.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-14 — M1-9 README and `.gitignore` match the tool — reviewer blocks on R1
- Changed: nothing yet; reviewer report received. Code, `.gitignore`, workflow and Dockerfile changes found sound; "about 2,000 minutes", the button wording and the CLAUDE.md line confirmed against GitHub's pages.
- Gates: developer pass · tester pass · reviewer block (R1 Medium) · QA open · PM merge: covered by the PM's instruction of 2026-12-08
- Open findings: R1 (Medium) GitHub turns scheduled workflows off in a new fork and the README never says to turn the Daily job scan back on, so a fork user waits for runs that never come · R2 (Low, tester T2) `--all` HTML report says "matching roles (M new)" · R3 (Low) Dependabot-on-a-fork menu path is out of date · R4 (Low) the bypass-list advice does not work for classic branch protection or the Actions bot; "limits who can push" not named · R5 (Low) Linux folders made by the old root image break the new non-root image · R6 (Low) Dependabot docker updates can move Python off 3.12 · R7 (Low) the folder error gives Docker advice for any folder · R8 (Low) an unreadable settings path gives a traceback · R9 (Low) `python scripts/lock.py` still in three places · R10–R13 (Info).
- Decisions: lead — R1 to R9, and R10 to R13 where cheap, are fixed on this branch before QA.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-14 — M1-9 README and `.gitignore` match the tool — tester report
- Changed: 724218e, ca8e2dd, 45c11fe (tester: 199 edge tests for the problem blocks, `--all`, settings file naming, the tab hint, `.gitignore` with real `git check-ignore`, the workflow's `git add -f`, the Dockerfile user and pin, the README; 97 fail on the code before). Lead: CLAUDE.md line now also names the manual "Run workflow" (T1) and the test's xfail marker is removed. Suite: 1854 passed, 6 xfailed.
- Gates: developer pass · tester pass (T1 Minor, CLAUDE.md missed the manual run — fixed by the lead) · reviewer open · QA open · PM merge: covered by the PM's instruction of 2026-12-08
- Open findings: T2 (Info) an `--all` HTML report still shows "(N new)" and NEW badges though nothing is recorded — to be fixed on this branch with the reviewer's findings · T3 (Info, accepted limit) stack words that are also ordinary English (`react`, `swift`, `rust`, `ruby`, `java`, `node`) score on ordinary text — 6 strict xfails; added to Later · T4 (Info) old profile words in other test fixtures — owned by M1-12. Not checked: the Docker build on this branch (QA), the README's GitHub wording against GitHub's pages (reviewer and QA).
- Decisions: lead — T1 fixed by the lead (lead's own line); T3 goes to Later.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-11 — M1-9 README and `.gitignore` match the tool — developer report
- Changed: c79a253 (end-of-run list has its own block per reason, empty-board companies named with `ats:slug`, temporary-error heading no longer claims saved boards were kept, `--all` prints "not recorded as seen" instead of "N new", messages name the user's own settings file, a tab hint on YAML errors, Docker folder message says delete it and use `--mount`; shipped `stack` list drops ambiguous words); c1f5c19 (`output/` and `state/` git-ignored with the workflow using `git add -f` on four named files; Docker runs as user `app` on `python:3.12.16-slim`; Dependabot `docker` entry; bot commit email; skipped-file `::warning::`); 889e64f (README: min_score and location filter, Docker folders and user, Option 2 rules, enable and run buttons, lock steps for Python 3.12 and Dependabot); c0b5e85 (shared workflow test helpers in `tests/conftest.py`). Lead: CLAUDE.md line on `docs/index.html` and `DAILY_SCAN`. Suite: 1661 passed. Real local run and Docker run (uid 1000) work.
- Gates: developer pass · tester open · reviewer open · QA open · PM merge: covered by the PM's instruction of 2026-12-08
- Open findings: not checked against GitHub's own pages — the README wording for turning Dependabot on in a fork and for the push-blocking rules; the "about 2,000 minutes" figure for private repositories. Linux users whose id is not 1000 need `--user` (documented, not tested). The "rounded up to a minute" sentence was removed, not confirmed.
- Decisions: lead — the CLAUDE.md line is part of M1-9, which the PM's instruction covers, so the lead made it.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-11 — M1-11 Pinned, hashed packages — QA and local merge
- Changed: QA pass (commit 75cf513, `docs/qa/M1.md` "M1-11"): README setup and check command work in a fresh 3.12 venv (1623 passed); real GoCardless run gives a report; the README Docker build installs only the six pinned packages from wheels and the container writes the report; `scripts/lock.py` on 3.12 rewrites the lock unchanged, on 3.9 and 3.13 it refuses with one line; an altered hash and an unhashed line are both refused. Merged into `main` with `--no-ff`; M1-11 ticked.
- Gates: developer pass · tester pass · reviewer approve with notes (R1–R7 fixed) · QA pass with notes · PM merge: the PM's instruction of 2026-12-08, "go ahead and finish the remaining M1 items"
- Open findings (none Medium or higher): Q-1 and Q-2 (Minor) README wording for the lock script and the Dependabot steps, moved to M1-9 · Q-3 to Q-6 (Info). Not observed: the workflow on a real GitHub runner, Docker on x86_64, a Dependabot pull request — to check after publishing.
- Decisions: none new.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-11 — M1-11 Pinned, hashed packages — reviewer report and fixes
- Changed: reviewer approved with notes (R1–R7, all Low). 3a7f880 (developer: Dependabot pip updates grouped into one pull request, with plain steps to check one before merging; the lock script refuses to run on a Python other than 3.12, ignores the user's pip settings and always uses pypi.org, cleans up its temporary file, reads and writes UTF-8; both installs add `--only-binary=:all:` so no package is built from source). eee3803, 7a11b4e (tester: R7 test fixes, 11 tests confirming R1–R6, 9 of which fail on the code before). A fresh 3.12 venv install with both flags works; a regenerated lock is byte-identical. Suite: 1623 passed.
- Gates: developer pass · tester pass · reviewer approve with notes (R1–R7 fixed; security and privacy review found nothing at Medium or higher) · QA open · PM merge: covered by the PM's instruction of 2026-12-08
- Open findings: not yet run — the Docker build and a real GitHub runner install; Dependabot's first pull request against the lock should be looked at under Insights > Dependency graph > Dependabot after publishing. Reviewer housekeeping: the Docker base image is not pinned and Dependabot has no docker entry (base image pin is already in M1-9; the docker entry is added there).
- Decisions: lead — all seven Low findings fixed before QA rather than deferred.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-11 — M1-11 Pinned, hashed packages — tester report and T1 fix
- Changed: 9a86afa (tester: 32 edge tests for the lock script, lock content and install bypasses; scratch-venv install from the lock works and `requirements-dev.txt` brings in pytest); cc38bc2 (developer: the lock script refuses an empty resolution and writes the lock atomically). Suite: 1604 passed.
- Gates: developer pass · tester pass (T1 Minor: an empty pip resolution overwrote the lock with a header-only file — fixed in cc38bc2) · reviewer open · QA open · PM merge: covered by the PM's instruction of 2026-12-08
- Open findings: not yet run — the lock script against live PyPI, the Docker build, a real GitHub runner install; lock resolution is per platform (no markers in today's tree).
- Decisions: none new.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-11 — M1-11 Pinned, hashed packages — developer report
- Changed: `requirements-lock.txt` pins requests, PyYAML and their four dependencies with every sha256 hash from PyPI; the workflow and Dockerfile install it with `--require-hashes`; `pytest` moved to `requirements-dev.txt`; `scripts/lock.py` (standard library and pip only, `pip install --dry-run --report`) remakes the lock; README "Updating the pinned packages"; `CLAUDE.md` check-command line names `requirements-dev.txt`. Commits 7f52297, 9e3bf2b; main merged in (db20352). Suite: 1572 passed. Fresh venv install from the lock works, a real GoCardless run works, and a tampered hash is refused.
- Gates: developer pass · tester open · reviewer open · QA open · PM merge: covered by the PM's instruction of 2026-12-08
- Open findings: S1 (Low) fixed, to be confirmed · not yet run: the Docker build and a real GitHub runner install · Dependabot's pull requests against the lock file are documented but not seen.
- Decisions: developer — the lock is named `requirements-lock.txt` because Dependabot's pip support reads `.txt` files only; it holds every published file's hash so one file works on Linux, macOS and arm64.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-11 — P1 Git history — PM decision
- Changed: plan updated with D8 and new item M1-12 (scrub the old profile from the tracked files; fresh history at release).
- Gates: not applicable (decision only)
- Open findings: none new. P1 closed by D8.
- Decisions: PM, 2026-12-11, word for word: "go with recommendation" — the recommendation was "Publish fresh history" (the public repository starts from one commit of the cleaned tree). Lead: the history is replaced only at release, with the PM's approval to push at that time; the old history stays in a local backup branch that is never pushed.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-10 — M1-3 Private settings and neutral examples — QA and local merge
- Changed: QA pass (commit 5e9e563, `docs/qa/M1.md` "M1-3"): shipped defaults run with no local files; own `config.local.yaml` and `companies.local.yaml` are used, named on the Settings line and not shown by `git status`; each error case gives one line and exit 1; a named partial `--config` falls back to `config.yaml`; `--all` found all 13 example companies with no errors; Docker with one file mounted by `--mount` works and a missing file fails as the README says. Suite: 1062 passed. Merged into `main` with `--no-ff`; M1-3 ticked.
- Gates: developer pass · tester pass · reviewer approve with notes · QA pass · PM merge: the PM's instruction of 2026-12-08, "go ahead and finish the remaining M1 items"
- Open findings (none Medium or higher): QA M1–M4 (Minor) and I1 (Info) wording, moved to M1-9 · reviewer N1, N3 in M1-9 · P1 (git history) waiting on the PM.
- Decisions: none new.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: P1 needs the PM's answer before publication.

## 2026-12-10 — M1-3 Private settings and neutral examples — developer, tester and reviewer reports
- Changed: `config.local.yaml` and `companies.local.yaml` (git-ignored) are read beside the shipped files: config keys replace the shipped ones whole, the local `companies` list replaces the shipped list; a named `--config` is laid over the shipped `config.yaml`; `--positions` and `POSITIONS` still win; one line says which settings files were used; bad files or values give a one-line error and exit 1; one value where a list is expected is a list of one (reviewer C6). Shipped `config.yaml` and `companies.yaml` are a neutral, commented example profile of 13 companies, all with a live board (D7). README "Your own settings". Commits d09c934, 5fcb3ee, 8e0c617 (developer); f4ac3ef (tester: 172 edge tests, 7 strict xfails); 8668fff (developer: tester F1–F5); f0e5e71 (tester); e10cc06 (developer: reviewer R2–R6); 8c2b01d (tester: reviewer R1). Suite: 1062 passed, with and without real local files present.
- Gates: developer pass · tester pass (F5 Major unquoted `0123` slug read as octal; F2 Major named partial `--config` crashed; F1, F3, F4 Minor — all fixed) · reviewer approve with notes (first review blocked on R1 Medium: a test failed once a user had their own settings files; R2 Medium: a misspelt weight name silently zeroed every weight; both fixed and confirmed, R3–R6 Low fixed) · QA open · PM merge: covered by the PM's instruction of 2026-12-08
- Open findings: N3 (Low) per-company notes still say `companies.yaml` and N1 (Info) "No positions set" names `config.local.yaml` even with `--config` — both moved to M1-9 · N2 (Info) one error has no line number · I1, I2 (Info) · P1 (Info, for the PM): the old personal search profile is still in git history, some test fixtures and this log.
- Decisions: lead — F5: a slug must be text (a number asks for quotes); F2: a named `--config` is laid over the shipped `config.yaml`; F3: the old `include_titles` key is used as `positions` when `positions` is not set; reviewer's Later line for unknown top-level keys added.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: P1 needs the PM's answer (fresh history or keep it) before publication.

## 2026-12-10 — M1-5 and M1-8 Safe report links and CSV — reviewer confirmation, QA, local merge
- Changed: fa782bf (developer: NUL removed from all job text, reviewer N3), 015c5b4 (tester: NUL cases; 23 tests fail on the code before), d053b0f (QA evidence, `docs/qa/M1.md` "M1-5 and M1-8", two screenshots). Lead: README sentence says where the apostrophe goes (QA Q-A). Suite: 1190 passed. Merged into `main` with `--no-ff`; M1-5 and M1-8 ticked.
- Gates: developer pass · tester pass · reviewer approve with notes (R1, N1, R7, N3 confirmed fixed; checked in LibreOffice with formulas on, comma and `;` mode: no crafted cell is evaluated) · QA pass (real run; 22 crafted jobs in the browser: unsafe links shown as plain text, all rows present, no script ran; crafted CSV in LibreOffice: 0 formula cells, control file does give a formula) · PM merge: the PM's instruction of 2026-12-08, "go ahead and finish the remaining M1 items"
- Open findings (none Medium or higher): R6/F9/Q-B (Info) Microsoft Excel and Numbers not checked — Excel's first-run "Copilot" window blocked scripting and Numbers opened no document; QA stopped rather than work around it · F8 (Info) `|` or tab chosen by hand as the import separator is not protected · F5/Q-D (Info) a title like "QA Engineer, +1 year contract" shows a stray apostrophe in the CSV · Q-C (Info) a non-web url like `javascript:` is written as text in the CSV · N2 (Info) a role whose url had surrounding spaces or a NUL shows as new once after the upgrade · R5 cleanup left.
- Decisions: lead — merge under the PM's instruction; the Excel and Numbers check goes to the PM's "what only you can check" list.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-09 — M1-5 and M1-8 — reviewer blocks the R1 fix; fix redone
- Changed: reviewer re-checked 2d2bbd9 and blocked: putting the apostrophe at the start of the whole cell does not protect the new cell that a `;`-locale spreadsheet starts at the `;` (for example `x;=cmd…` still gives a cell `=cmd…`); the tests only checked that an apostrophe was added, and the README claimed opening the file "cannot run anything". QA's run was stopped and withdrawn before it was used (nothing of it committed; HTML link checks passed and are kept in `qa-artifacts/M1-5-8/`). Developer redid the fix in 234f65f: an apostrophe goes straight after each `;`, `,` or line break that comes before a formula character; new tests split the written file the way a `;` or `,` spreadsheet does and assert no cell starts with a formula character (75 failed on 2d2bbd9); README sentence now says what is done without a guarantee. 25 tester tests pin the old output and are being updated.
- Gates: developer pass · tester updating · reviewer block (to re-check) · QA to re-run · PM merge: covered by the PM's instruction of 2026-12-08
- Open findings: R1 (Low) fix redone, to be confirmed · N1 (Low, README claim) fixed in 234f65f, to be confirmed · R7 plan wording to follow R1 · N2 (Info): trimming a URL changes its "seen" key, so such a role shows as new once after the upgrade.
- Decisions: lead — the earlier entry's "R1 fixed in 2d2bbd9" was wrong and is corrected; QA is told LibreOffice, Numbers and Excel are installed, so the CSV is opened in a real spreadsheet.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-09 — M1-5 and M1-8 Safe report links and CSV — developer, tester and reviewer reports
- Changed: `is_web_url` (only `http://` and `https://` job URLs are linked in the report; others show the title as plain text) and `csv_safe` (formula-looking text cells get a leading quote) in `scraper.py`; README explains the leading apostrophe. Commits 52a371f (developer), 7184fc3 (tester: 110 edge tests), 84b92f8 (developer: tester F1), b4d2443 (tester), 2d2bbd9 (developer: reviewer R1, R2, R4), aab2610 (tester: tests to the new rules, reviewer R3). Suite: 923 passed.
- Gates: developer pass · tester pass (no Blocker, Major or Minor open) · reviewer approve with notes (confirmation of fixes requested) · QA open · PM merge: covered by the PM's instruction of 2026-12-08
- Open findings: reviewer R1 (Low, security: formula after `;` in a `;`-separator locale) — 2d2bbd9 did NOT fix it for text cells (see the next entry) · R2 (Low, README) fixed · R3 (cleanup, test message) fixed · R4 (Info, trim spaces around a URL) taken · R5 cleanup left · R6 (Info): QA to open a crafted `jobs.csv` in a real spreadsheet if one is on the machine · R7 (Info, plan wording) fixed in this commit. Tester F5 (Info): a title like "QA Engineer, +1 year contract" gets a harmless leading apostrophe; F2, F3, F6 Info.
- Decisions: lead — tester F1: a `url` that is a real web link is written unchanged; any other `url` goes through the same quoting as other cells (this tightens M1-8's "url column is unchanged"). Lead — reviewer R1: fix it rather than ask the PM to accept the risk. Developer's choice, accepted by the lead pending reviewer confirmation: in a web link, only a `;` or `,` directly before a formula character is percent-encoded, so the link still opens.

## 2026-12-09 — M1-1 Licence file — all gates and local merge
- Changed: `LICENSE` (standard MIT text, "Copyright (c) 2026 Thamzy265"), README "Licence" section, Dockerfile copies `LICENSE` into the image. Commits 92a94f6 (developer), 9b7a011 (tester: 7 tests, 5 failed before the file existed), b495524 (developer: reviewer I1), 03e8b6a (tester: reviewer R1–R3), b56dc85 (lead: R4, PM decisions recorded), ea4e5fb (QA evidence, `docs/qa/M1.md` "M1-1"). Suite: 701 passed. Merged into `main` with `--no-ff`; M1-1 ticked.
- Gates: developer pass · tester pass (no defects; licence text matches the standard MIT text word for word) · reviewer approve (R1–R4 and I1 confirmed fixed, no new findings) · QA pass (Docker image contains `LICENSE`; `--company gocardless` still works) · PM merge: the PM's instruction of 2026-12-08, "go ahead and finish the remaining M1 items"
- Open findings: none. Reviewer I2 (Info): dependencies are pip-installed, not vendored, and all their licences can be used alongside MIT; no NOTICE file needed unless code is vendored or the image is published. QA Info: `.gitignore` covers only `output/report.html`, so a real run leaves `output/jobs.csv` and `state/` untracked (already M1-9).
- Not confirmed until pushed: GitHub detecting the licence as MIT; the README link on GitHub.
- Decisions: none new.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-09 — PM decisions: licence holder and example settings
- Changed: nothing in the code. `docs/PLAN.md` marks D1a decided, adds D7, and adds a neutral-profile criterion to M1-3.
- Gates: n/a
- Open findings: n/a
- Decisions: PM, 2026-12-09, word for word, answering "Whose name should go on the MIT licence as copyright holder?": "Use Thamzy265". PM, 2026-12-09, word for word, answering "Should the example settings switch to a neutral profile?": "Yes, go neutral". Lead's reading (the lead's, not the PM's words): the shipped `config.yaml` and `companies.yaml` become a neutral example profile as part of M1-3, and a user's own settings go in the private override files.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none.

## 2026-12-09 — M1-2 Opt-in daily workflow — merged into `main` locally
- Changed: `feat/opt-in-workflow` merged into `main` with `--no-ff` (merge commit 134355f). Suite on `main` after the merge: 692 passed. M1-2 ticked in the plan. Nothing pushed; the repository has no remote.
- Gates: developer pass · tester pass · reviewer approve with notes · QA pass · PM merge: the PM's instruction of 2026-12-08, word for word: "go ahead and finish the remaining M1 items"
- Open findings: none Medium or higher. Low and Minor notes are under M1-9; S1 is M1-11.
- Decisions: lead — next item is M1-5 with M1-8 on one branch, `fix/safe-output`.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: M1-1 needs the copyright holder name from the PM; P1 (example settings) needs the PM's answer.

## 2026-12-09 — M1-2 Opt-in daily workflow — reviewer confirmation and QA re-check
- Changed: reviewer re-read the branch at 546c09f and confirmed R1, R2, N2 and N3 fixed; verdict stays approve with notes. QA re-ran the workflow's own steps, taken fresh from the YAML, against a stand-in remote (commit 9665dc2, `docs/qa/M1.md` "M1-2 re-check"): exactly four files committed; a second pass says "Nothing to commit."; a commit pushed by someone else in between is kept; a symlink in place of `state/seen.json`, a symlinked `docs` folder and an 11 MB page are each skipped with a message and not committed; exactly 10 MB is accepted. QA's first-real-run checklist now has 19 items. Scratch clones deleted. Lead: moved the M1-11 block in the plan out of the middle of M1-10 (P1) and added the README notes to M1-9.
- Gates: developer pass · tester pass · reviewer approve with notes · QA pass · PM merge: covered by the PM's instruction of 2026-12-08
- Open findings (all Low, Minor or Info; none Medium or higher): P1 fixed by the lead in this commit · N4 and Q6 (README Option 2 wording: which rules block the push, two terms unexplained, button names, how to tell the daily run is on, the "rounded up to a minute" sentence unconfirmed) moved to M1-9 · Q5 Info (a skipped file leaves the run green with only a log line) noted under M1-9 · S1 is plan item M1-11 · N1 left.
- Decisions: lead — merge M1-2 into `main` locally under the PM's instruction of 2026-12-08.
- Not confirmed (nothing has run on GitHub): everything on QA's 19-item checklist; the cost figure of 60 to 120 minutes a month; how GitHub labels a run where both jobs are skipped; the Pages-on-a-private-repository and 2,000-minute sentences in the README.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: M1-1 needs the copyright holder name from the PM; P1 (example settings) needs the PM's answer.

## 2026-12-08 — M1-2 Opt-in daily workflow — developer report (fixes for R1, R2, N2, N3, Q1, Q2, Q4)
- Changed: commits bce1817 (R1: both jobs check out the branch tip; R2: one waiting place per branch, comment corrected), 19003b7 (N3: the publish step copies only plain files up to 10 MB and says which it skipped), b68ecf3 (README Option 2: where the button is, Variables not Secrets, skipped runs are normal, Pages after the first run, branch protection, the 60-day rule, cost 60 to 120 minutes a month). 4 new or changed tests failed before the change. No tester test needed changing. Lead commit: `pytest.ini` limits test collection to `tests/`, because QA's scratch copies under the git-ignored `qa-artifacts/` broke a bare `python -m pytest -q`. Suite: 692 passed (lead re-ran the plain check command).
- Gates: developer pass · tester pass · reviewer approve with notes (confirmation requested) · QA pass (re-check requested) · PM merge: covered by the PM's instruction of 2026-12-08 once the gates pass
- Open findings: R1, R2, N2, N3, Q1, Q2, Q4 marked fixed, to be confirmed. S1 is plan item M1-11. N1 left.
- Decisions: lead — added `pytest.ini` directly (test configuration only); the reviewer is asked to look at it.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: M1-1 needs the copyright holder name from the PM; P1 (example settings) needs the PM's answer.

## 2026-12-08 — PM instruction: finish the remaining Milestone 1 items
- Changed: nothing in the code. The PM asked what was left, was given the list, and answered.
- Gates: n/a
- Open findings: n/a
- Decisions: PM, 2026-12-08, word for word: "go ahead and finish the remaining M1 items". Lead's reading (the lead's, not the PM's words): this approves carrying each remaining Milestone 1 item through all four gates and merging it into `main` locally once developer, tester, reviewer and QA have passed with no finding of Medium or higher open. It does not approve pushing, publishing, tagging, installing tools, or accepting a risk of Medium or higher; those still come back to the PM. M1-11 is done inside Milestone 1, so the unpinned-packages risk is closed, not accepted. M1-5 and M1-8 go through the gates together on one branch (both are small output-safety changes in the same two functions).
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: M1-1 needs the copyright holder name from the PM; P1 (example settings) needs the PM's answer.

## 2026-12-08 — M1-2 Opt-in daily workflow — reviewer report
- Changed: reviewer read `main...feat/opt-in-workflow` at 9191c4c and checked it against GitHub's documentation and the pinned actions' source. Verdict: approve with notes. D3 closed (with the R1 caveat) and S2 closed. All eight acceptance criteria met. 105 of the 123 new workflow tests fail on `main`. Privacy: no issues. Suite on a scratch copy: 687 passed.
- Gates: developer pass (fixes requested) · tester pass · reviewer approve with notes · QA pass on what can be checked here · PM merge waiting
- Open findings (all Low or cleanup): R1 a run that waited behind another, or a re-run, scans from an old commit, shows old roles as new and then fails to push · S1 the Python packages are not pinned or hashed, so a bad upstream release would run in the scan within a day and could plant its own page at `docs/index.html`; pytest is installed in the workflow for no reason · R2 one waiting place is shared by all branches, so a newer waiting run replaces an older one · N2 README does not mention branch protection, the 60-day rule, or where the Run workflow button is · N3 the publish step does not check that the handed-over files are plain files of a sane size · N1 some tests match exact wording.
- Decisions: lead — fix R1, R2, N2 and N3 now, with QA's README points Q1, Q2 and Q4. S1 becomes new plan item M1-11, due before publication. N1 left as is. Noted under M1-9: the bot's commit email is not GitHub's documented bot address; `CLAUDE.md` says `docs/index.html` is written by the daily workflow, which after this change is only true where `DAILY_SCAN` is set.
- Reasoned only, not confirmed (nothing has run on GitHub): how an all-skipped run is listed; pull and push with the checkout's stored credentials; whether bot commits count as activity for the 60-day rule; the upload step needing no extra permission.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: M1-1 needs the copyright holder name from the PM; P1 (example settings) needs the PM's answer.

## 2026-12-08 — M1-2 Opt-in daily workflow — QA report
- Changed: QA ran the workflow's own steps by hand against a stand-in git remote in `qa-artifacts/M1-2/` (commit d2e7d44; evidence in `docs/qa/M1.md` section M1-2, one screenshot). Verdict: pass for everything checkable on this machine. The commit holds exactly the four files; an identical second pass says "Nothing to commit."; a commit pushed by someone else in between is kept and the push lands; stray files in the hand-over are not committed. GitHub's documentation agrees with the workflow and the README on each point checked. The four pinned ids match GitHub. `--company gocardless` still works.
- Gates: developer pass · tester pass · reviewer open · QA pass on what can be checked here · PM merge waiting
- Open findings: Q1 Minor (README says 30 to 60 minutes a month; with two jobs it is more likely 60 to 120) · Q2 Minor (no mention that GitHub turns scheduled runs off after 60 days without activity) · Q3 Info (only one run can wait) · Q4 Minor (README steps: name the "New repository variable" button and warn against the Secrets tab; the Pages step comes before any run has made the page; say a grey skipped run is normal).
- Decisions: none. Not observed: any real run on GitHub. A 17-line checklist for the first real run is in `docs/qa/M1.md`.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: M1-1 needs the copyright holder name from the PM; P1 (example settings) needs the PM's answer.

## 2026-12-08 — M1-2 Opt-in daily workflow — developer fixes and tester follow-up
- Changed: developer commit 2c77ca5 (F1: the README now says to delete `DAILY_SCAN` or set it to `false` to turn the daily run off) and 4881f82 (the workflow runs on branches only: `github.ref_type == 'branch' && (manual run || DAILY_SCAN is true)`). That change turned 17 tester tests red because their stand-in for GitHub's condition rules did not know `github.ref_type`; the developer left them alone and reported it. Tester commit ca2c9af updated the stand-in, added tag cases and a truth-table test for the condition, and replaced the developer's weak rewrite of the F1 test with one that checks the README wording against what the condition does. Suite: 687 passed, 0 expected failures (lead re-ran it).
- Gates: developer pass · tester pass · reviewer open · QA open · PM merge waiting
- Open findings: none. F1 closed.
- Decisions: none new. Process note: the branch was red between 4881f82 and ca2c9af; nothing was merged in that state.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: M1-1 needs the copyright holder name from the PM; P1 (example settings) needs the PM's answer.

## 2026-12-08 — M1-2 Opt-in daily workflow — tester report
- Changed: tester added 92 cases in `tests/test_workflow_edges.py` (commit 6127a3d). About half run the workflow's real shell steps with bash against throwaway git repositories: the four files are committed by name only; stray and oddly named files are never committed; nothing changed means no commit; a moved remote is taken in before the push; a conflicting remote change fails after three tries and leaves the remote untouched; branch names with shell characters are never executed. The rest check structure (triggers, the opt-in condition, permissions, pins, no secrets in the scan job). 72 fail on the old workflow. Suite: 671 passed, 1 expected failure (F1) — lead re-ran it.
- Gates: developer pass (two small fixes requested) · tester pass with one finding · reviewer open · QA open · PM merge waiting
- Open findings: F1 Minor — the README says any value other than `true` turns the daily run off, but GitHub ignores capitalisation, so `TRUE` still turns it on — to developer.
- Decisions: lead — (1) a missing `report.html` fails the collect step: confirmed as right, so state is never published with a stale report. (2) The wasted 15-second wait after the third failed push: left as is. (3) A manual run started from a tag must not try to push: the workflow runs for branches only — to developer. (4) If `output/jobs.csv` is ever git-ignored the publish step would fail: noted under M1-9. (5) The publish job trusts what the scan job hands over, so a hostile package could put its own page at `docs/index.html` (and nothing else): accepted by design; the reviewer is asked to look at it.
- Not testable without GitHub: the opt-in condition as GitHub evaluates it, the skipped-run display, artifact upload and download, token scopes, the schedule firing, branch protection.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: M1-1 needs the copyright holder name from the PM; P1 (example settings) needs the PM's answer.

## 2026-12-07 — M1-2 Opt-in daily workflow — developer report
- Changed: branch `feat/opt-in-workflow`, commits b7c1de8 (N1: two test names fixed), 00f2fa0 (workflow, Dependabot, tests), d4e6f6d (README). The workflow is now two jobs: `scan` (read-only token, not kept after checkout) runs the tool and hands four files over as an artifact; `publish` (write token) only commits those four files by name and pushes, after taking in new commits, with three tries. The scheduled run is skipped unless the repository variable `DAILY_SCAN` is `true`; the manual button always runs. One run at a time; 20-minute limit per job. Four actions pinned to commit ids. `.github/dependabot.yml` watches actions and pip weekly. README Option 2 says how to turn the daily run on and off. 16 new tests in `tests/test_workflow.py` (15 failed on the old workflow). Suite: 580 passed (lead re-ran it).
- Gates: developer pass · tester open · reviewer open · QA open · PM merge waiting
- Open findings: none. N1 from M1-6 fixed.
- Decisions: lead — the two-job split is accepted (GitHub gives permissions per job, not per step). Lead checked all four pinned ids against GitHub with `git ls-remote`: checkout v7.0.1, setup-python v7.1.0, upload-artifact v7.0.2, download-artifact v8.0.2 — each id matches its tag, and each is the newest tag.
- Not verifiable here: the repo has no remote, so the workflow has never run on GitHub. Syntax is checked by parsing only (`actionlint` is not installed). First real run is after publication.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: M1-1 needs the copyright holder name from the PM; P1 (example settings) needs the PM's answer.

## 2026-12-07 — M1-6 Seen history — merged into main (local)
- Changed: `fix/seen-history` merged into `main` with `--no-ff` (merge commit 942ef65). Suite on `main`: 564 passed. M1-6 ticked in the plan; reviewer findings C2 (Medium) and C5 are closed. Nothing pushed; the repo has no remote.
- Gates: developer pass · tester pass · reviewer approve with notes · QA pass · PM merge approved
- Open findings: N1 Low (two stale test names) — to the developer with M1-2. R5 Low — in M1-9.
- Decisions: PM, 2026-12-07, asked "Do you approve merging the seen-history change into main locally?" — answer, word for word: "Approve merge".
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: M1-1 needs the copyright holder name from the PM; P1 (example settings) needs the PM's answer.

## 2026-12-07 — M1-6 Seen history — reviewer confirmation and QA re-check
- Changed: reviewer confirmed R1, R2, R3, R4 and R6 fixed in 7b360dd (13 new or changed tests fail on the code before it; suite 564 passed on a scratch copy); no tester test was weakened; the unreadable-file check runs before any network call. Verdict: approve with notes. QA re-ran its checks on the real tool (commit 5a4af8d, subsection "M1-6 re-check" in `docs/qa/M1.md`): pass, no findings — new then 0 new; `--all` leaves the history byte-identical; a failed report write leaves it unchanged; a damaged file gives one warning and a `.damaged` copy with the old contents; an unreadable file or a directory stops the run with one line, exit code 1, before scanning; a symlinked history is written through; modes kept; Docker twice.
- Gates: developer pass · tester pass · reviewer approve with notes · QA pass · PM merge waiting
- Open findings: N1 Low (two tester test names still say "warns and starts fresh" though they now assert a stop) — to the developer with the next item's brief. R5 Low — in M1-9.
- Decisions: lead — N1 does not hold the merge. Reviewer and lead agree a `.damaged` copy committed by the daily workflow before M1-9 lands is harmless (public job keys only). Not observed by QA: Docker on a Linux host; an unreadable `ats_cache.json` on the real tool (covered by a unit test); Windows; concurrent runs.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: M1-1 needs the copyright holder name from the PM; P1 (example settings) needs the PM's answer.

## 2026-12-07 — M1-6 Seen history — developer report (fixes for R1–R4, R6)
- Changed: commit 7b360dd. R1: a state file that cannot be read stops the run before any scraping with one plain line and exit code 1; a damaged one is copied to `<name>.damaged` before the fresh start, and the warning says so. R2: `run()` never saves the history; the caller saves it after the reports. R3: a symlinked state file is written through. R4: the temp file is created so the system applies the umask; the umask flip is gone; the file is flushed to disk before the move. R6: the mode test covers three umasks. 9 new tests failed before the change. Tests changed: 4 developer tests and 7 tester tests updated for the new `run()` contract or the new unreadable-file rule (two tester expectations changed from "warn and start fresh" to "stop", by lead decision). Suite: 564 passed (lead re-ran it).
- Gates: developer pass · tester pass · reviewer approve with notes (confirmation of the fixes requested) · QA pass (re-check of the damaged and unreadable cases requested) · PM merge waiting
- Open findings: R1–R4 and R6 marked fixed, to be confirmed by the reviewer. R5 in M1-9.
- Decisions: lead — one commit for all five accepted (same two functions). `state/*.damaged` joins `state/*.tmp` in M1-9's `.gitignore` line.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: M1-1 needs the copyright holder name from the PM; P1 (example settings) needs the PM's answer.

## 2026-12-07 — M1-6 Seen history — reviewer report
- Changed: reviewer read `main...fix/seen-history` at 919dc42. Verdict: approve with notes. C2 (Medium) closed and C5 closed, each with tests that fail on `main`. All six acceptance criteria pass. `main()` cannot record roles as seen without both reports written, including under the daily workflow. Security and privacy: no findings. 62 of the 86 new test cases fail on `main`'s code. Suite on a scratch copy: 551 passed.
- Gates: developer pass (fixes requested for R1–R4, R6) · tester pass · reviewer approve with notes · QA pass (re-check of the damaged-file case to follow the fixes) · PM merge waiting
- Open findings (all Low): R1 an unreadable or damaged history file is reported as damaged and then overwritten with no copy kept · R2 `run()` still saves the history by default, a trap for later callers such as notifications · R3 a symlinked state file is replaced by a plain file · R4 the umask is read by briefly changing it · R5 a hard kill can leave a `state/*.tmp` file a local user could commit · R6 the mode test covers one umask only.
- Decisions: lead — fix R1, R2, R3, R4 and R6 now (one function, small, and R1 is the only way this item can lose a user's history). R5 goes to M1-9 (`state/*.tmp` in `.gitignore`; the workflow names the two state files when adding them). Reviewer notes added to the Milestone 3 notes: no fsync before the move; a saved board entry with an unknown job system is never rediscovered.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: M1-1 needs the copyright holder name from the PM; P1 (example settings) needs the PM's answer.

## 2026-12-07 — M1-6 Seen history — QA report
- Changed: QA ran the real tool on `fix/seen-history` (commit 4c67c94; evidence in `docs/qa/M1.md` section M1-6, two screenshots). Verdict: pass, 8 of 8 checks. First run 1 new, second run 0 new; `--all` leaves the history untouched and a normal run after it still shows the role as new; a second company adds only its own entries; a failed report write leaves the history absent or byte-identical and the roles are new again on the next run; damaged state files give one warning each; file modes kept; Docker run works and the host user can read the history.
- Gates: developer pass · tester pass · reviewer open · QA pass · PM merge waiting
- Open findings: none. Note: an `--all` run still prints "N new" at the end; wording is in M1-9.
- Decisions: none. Not observed: Docker on a Linux host (ownership of files written by a root container), a CSV write failure, a full disk, concurrent runs, Windows. The earlier `vc-job-scraper` Docker image is now untagged after QA's rebuild; left in place.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: M1-1 needs the copyright holder name from the PM; P1 (example settings) needs the PM's answer.

## 2026-12-07 — M1-6 Seen history — developer report (fixes for F1, T3)
- Changed: commit 919dc42. F1: a state file with very deep nesting now gives the warning and a fresh start (the tester's expected-failure marker is removed and the test passes). T3: a new state file follows the user's umask (0644 by default) and an existing file keeps its mode; 4 new tests, which failed before the fix. Suite: 551 passed, 0 expected failures (lead re-ran it).
- Gates: developer pass · tester pass · reviewer open · QA open · PM merge waiting
- Open findings: none open; F1 and T3 fixed, to be looked at by the reviewer with the rest.
- Decisions: lead — both fixes in one commit is accepted (same lines). Developer note for the reviewer: the umask is read with a brief `os.umask(0)` and restore, only when the file is new and after the scraping threads have finished.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: M1-1 needs the copyright holder name from the PM; P1 (example settings) needs the PM's answer.

## 2026-12-07 — M1-6 Seen history — tester report
- Changed: tester added 56 cases in `tests/test_seen_history_edges.py` (commit e675c29): odd and damaged state files, save failures, interrupted report writes, `--all`/`--company`/`--positions` combinations, the `run()` contract, cache behaviour. 38 of them fail on the old code. No production code changed. Suite: 546 passed, 1 expected failure (F1) — lead re-ran it.
- Gates: developer pass (two fixes requested) · tester pass with one finding · reviewer open · QA open · PM merge waiting
- Open findings: F1 Minor — a state file with very deep nesting crashes with a traceback instead of the warning (RecursionError not caught) — to developer. T3 Minor (raised as a question) — state files are now created readable by the owner only (0600, was 0644), which can stop a host user reading a file written by Docker — to developer.
- Decisions: lead — (1) a run with no matching roles may write an empty history file: accepted, harmless. (2) A failed write of the saved-boards file still stops the run, as before: not changed in this item; noted for Milestone 3. (3) File permissions must stay as they were (follow the user's umask): fix now. (4) `seen.json` being a directory: warn on load, error on save after the reports are written: accepted. Not tested: Windows, concurrent runs, Docker/Actions (QA covers Docker).
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: M1-1 needs the copyright holder name from the PM; P1 (example settings) needs the PM's answer.

## 2026-12-07 — M1-6 Seen history — developer report
- Changed: branch `fix/seen-history`, commit 3c8cb43. `main()` now saves `state/seen.json` only after both reports are written (`run(..., record_seen=False)`, history returned as `stats["seen"]`). A run with `--all` never changes the history. Both state files are written to a temporary file and moved into place; a damaged state file gives one warning line and a fresh start. README item 4 and the `--all` line say `--all` does not record roles as seen. 26 new tests in `tests/test_seen_history.py` (23 failed before the change). Suite: 491 passed (lead re-ran it).
- Gates: developer pass · tester open · reviewer open · QA open · PM merge waiting
- Open findings: C2 (Medium) and C5 marked fixed by the developer; to be confirmed by the reviewer.
- Decisions: none. Developer note: with `--all` the end-of-run line still says "N new"; wording belongs to M1-9.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: M1-1 needs the copyright holder name from the PM; P1 (example settings) needs the PM's answer.

## 2026-12-07 — M1-4 Empty boards — merged into main (local)
- Changed: `fix/empty-boards` merged into `main` with `--no-ff` (merge commit 7d31a02). Suite on `main`: 465 passed. M1-4 ticked in the plan. Nothing pushed; the repo has no remote.
- Gates: developer pass · tester pass · reviewer approve with notes · QA pass (one gap, stated) · PM merge approved
- Open findings: R3 Low, M4-1 Minor, M4-2 Minor — in M1-9. M4-3 Minor — in Later.
- Decisions: PM, 2026-12-07, asked "Do you approve merging the empty-boards change into main locally?" — answer, word for word: "Approve merge".
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: M1-1 needs the copyright holder name from the PM; P1 (example settings) needs the PM's answer.

## 2026-12-07 — M1-4 Empty boards — QA report
- Changed: QA ran the real tool on `fix/empty-boards` (commit 34ca87c, evidence in `docs/qa/M1.md` section M1-4, one screenshot). Verdict: pass with one gap. Criteria 2 to 6 pass. Criterion 1 is a partial pass: two full live scans finished cleanly, two companies were listed with their empty board named, no empty board was saved, and a third moved from an empty Workable board to its real Ashby board (37 roles). Workable rate-limited this machine (429), so the other formerly empty companies showed as temporary errors and a like-for-like before/after of all ten was not possible. The staged-failure checks pass: discovery stops at the first temporary failure, saves nothing, and does not call Lever's EU host. Suite: 465 passed. `output/` and `state/` cleaned up; tree clean.
- Gates: developer pass · tester pass · reviewer approve with notes · QA pass (one gap, stated) · PM merge waiting
- Open findings: M4-1 Minor (board named only on the company's own line; same as R3) and M4-2 Minor (heading says "saved boards kept" when nothing was saved) — both already in M1-9. M4-3 Minor (a full scan trips Workable's rate limit, on `main` too) — added to Later with a trigger.
- Decisions: lead — the QA gap is accepted for the merge request because the behaviour was shown live for three companies and by staged runs for the rest; the PM is told plainly. Not observed: concurrent workers sharing one cache; Docker run.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: M1-1 needs the copyright holder name from the PM; P1 (example settings) needs the PM's answer.

## 2026-12-07 — M1-4 Empty boards — reviewer confirmation of R1, R2
- Changed: reviewer confirmed R1 fixed (dc7acd9) and R2 fixed (524a3de: the two tests fail against `main`'s `scraper.py`, pass on the branch). Verdict: approve with notes. No production code changed since the first review.
- Gates: developer pass · tester pass · reviewer approve with notes · QA open · PM merge waiting
- Open findings: R3 Low (README.md lines 70-71 say the end-of-run list names the empty board; the code names it only on the company's line during the scan) — assigned to M1-9, which adds the board to the end-of-run summary.
- Decisions: lead — R3 is fixed by making the code match the README in M1-9, not by rewording the README now.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: M1-1 needs the copyright holder name from the PM; P1 (example settings) needs the PM's answer.

## 2026-12-07 — M1-4 Empty boards — developer report (fixes for R1, R2)
- Changed: developer fixed R1 (README: the migration sentence is removed; three plain lines say what the tool does) and R2 (the two weak tests now fail against `main`'s `scraper.py` and pass on the branch). Commits dc7acd9 and 524a3de. No production code changed. Suite: 465 passed.
- Gates: developer pass · tester pass · reviewer approve with notes (confirmation of the two fixes requested) · QA open · PM merge waiting
- Open findings: R1 and R2 marked fixed by the developer, to be confirmed by the reviewer.
- Decisions: none
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: M1-1 needs the copyright holder name from the PM; P1 (example settings) needs the PM's answer.

## 2026-12-07 — M1-4 Empty boards — reviewer report (Mode: branch)
- Changed: reviewer verdict on `fix/empty-boards`: approve with notes. Check command observed: 465 passed. No counter-example found: the only cache write in discovery is under "has roles"; M1-7's guarantee still holds; every `fetch_lever` outcome was traced and no failure is lost; request count and worst-case time are lower than on `main`. Against `main`'s `scraper.py`, 42 of the 61 new cases fail. Security 0 findings; privacy no issues.
- Gates: developer open (fixing R1, R2) · tester pass · reviewer approve with notes · QA not started · PM merge waiting
- Open findings: R1 Low — the README lines say "before this change" with no anchor, say "never" although saved and pinned empty boards are accepted, and the delete step has no effect for GitHub Actions users unless committed. R2 Low — two developer tests in `tests/test_empty_boards.py` (lines 24 and 54) also pass on the old code, so they do not check the fix.
- Decisions: none by the PM. Lead's decision on R1: the repository has never been published, so no user has a saved-boards file from before this change; the README drops the "delete once" migration line and says only what the tool does. The reviewer's idea of renaming the saved-boards file is not needed for the same reason. Placed in the plan: the empty-board `ats:slug` in the end-of-run summary → M1-9; the Lever pinning limit → M3 note.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: M1-1 needs the copyright holder name from the PM; P1 (example settings) needs the PM's answer.
- Reviewer notes kept for later items: M1-3 should test `slugs` given as one string (the empty-board note would name a one-letter board); a real board that is empty today can be passed over for a later unrelated board with roles (the README's "One catch" paragraph covers it).

## 2026-12-07 — M1-4 Empty boards — tester report
- Changed: tester added 44 test cases in `tests/test_empty_boards_edges.py` (commit 59d0ec9); all pass; suite 465. Against the old code 30 of the 44 fail; the other 14 lock behaviour this change must keep (request budget, pinned and saved boards, Lever host order). No bugs found.
- Gates: developer pass · tester pass · reviewer open · QA not started · PM merge waiting
- Open findings: none
- Decisions: none by the PM. The tester raised two questions; the lead keeps the current behaviour for both and recorded them as accepted limits under M3 in the plan: (1) a saved board that returns 404 keeps its entry when rediscovery finds only an empty board; (2) Lever `[]` on the main host is a clean answer, so the EU host is not asked.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: M1-1 needs the copyright holder name from the PM; P1 (example settings) needs the PM's answer.
- Gap the tester named: workers sharing one cache dict were not exercised concurrently.

## 2026-12-07 — M1-4 Empty boards — developer report
- Changed: size small (one module, no new data store, integration, trust boundary or personal data). Design note, UI spec, privacy: n/a. Developer built M1-4 on `fix/empty-boards` (commit 2590e4e). In discovery a board with 0 roles is skipped and not saved; if only empty boards were seen, the company is "not found" with a note naming the first empty board. Saved and pinned boards with 0 roles are still accepted. Discovery stops at the first temporary failure; Lever calls its second host only after a clean "not found" on the first (M1-7 reviewer R2). README: four lines on skipped empty boards and deleting `state/ats_cache.json` once. 17 new tests in `tests/test_empty_boards.py`; first failing run 11 failed, 5 passed; final 421 passed. No existing test changed.
- Gates: developer pass · tester open · reviewer not started · QA not started · PM merge waiting
- Open findings: none new.
- Decisions: none by the PM. Lead's design decisions: a saved board with 0 roles is kept and not rediscovered; the "not found" note names the empty board.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: M1-1 needs the copyright holder name from the PM; P1 (example settings) needs the PM's answer.
- Not verified by the developer: no live run. Known effect: a company whose real board is empty today is listed as not found until it is pinned.

## 2026-12-07 — M1-10 Report accessibility — merge approved and merged
- Changed: the PM approved the merge. `fix/report-accessibility` merged into `main` with `git merge --no-ff` (local only; nothing pushed). Box M1-10 ticked. Check command on main after the merge: 404 passed. QA findings F1 to F4 (M0) and reviewer C3 are closed.
- Gates: developer pass · tester pass · reviewer approve · QA pass · PM merge approved
- Open findings: Q4 and Q5 (Info). Remaining Medium: C2 (M1-6, due 2026-12-13).
- Decisions: PM said (2026-12-07): "Approve merge", in answer to "Do you approve merging the report accessibility changes into main locally?" No risk accepted by the PM.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: M1-1 needs the copyright holder name from the PM; P1 (example settings) needs the PM's answer.

## 2026-12-07 — M1-10 Report accessibility — reviewer and QA re-checks
- Changed: reviewer re-checked the Q1 and Q3 fixes: verdict approve, nothing open; check command 404 passed; in headless Chromium 6 columns at 699 px and 8 at 700 px, page 320 px wide at 320 px with the wider search box; the new tests fail on the code before the fixes; the reviewer agrees with the corrected focus-order line in the spec. QA re-verified in Chrome 158 (code at dec3568) and committed evidence (c807cab): 10 of 10 criteria pass, all automated; criterion 7 passes in full; Q1 and Q3 closed; regression of criteria 1, 3, 4, 5 and 10 identical to the first run; 7 new screenshots `docs/qa/M1/screens/M1-10-recheck-*.png`; the earlier video `qa-artifacts/M1-10/M1-10-keyboard-flow.webm` still stands. A new full live scan gave 114 roles from 38 of 43 companies; the board "Nothing" gave a temporary error this time. PM check steps: nothing.
- Gates: developer pass · tester pass · reviewer approve · QA pass · PM merge waiting
- Open findings: Q4 Info (the "New" header sits a few pixels higher than the button headers) and Q5 Info (the count reads "Showing 1 of 1 roles"). No Blocker, Major, Medium or Minor finding is open. QA findings F1 to F4 from M0 and reviewer C3 are closed.
- Decisions: none. No risk accepted by the PM.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: M1-1 needs the copyright holder name from the PM; P1 (example settings) needs the PM's answer.
- Not observed: a live screen reader; `aria-sort` in the accessibility tree dump (checked as an attribute after real key presses); an automated accessibility scan (none installed); real Windows high contrast, Safari, Firefox, devices.

## 2026-12-07 — M1-10 Report accessibility — developer report (fixes for QA Q1 and Q3)
- Changed: developer fixed Q1 (commit 0be585b: the two columns hide only below 700 px, `max-width:699px`) and Q3 (1e71835: search box `min-width:270px`, still `max-width:100%`). 2 new tests; final 404 passed. Three existing test expectations changed for the 700 px boundary only: `test_columns_hidden_below_700px_stay_hidden` (developer's) and the tester's `test_columns_seven_and_eight_are_hidden_only_by_the_700px_rule`, renamed `..._by_the_below_700px_rule`. Process slip reported by the developer: the first Q1 commit (76e5022) did not contain the code change because an edit command failed; the developer amended that unpushed commit, so 0be585b is the only Q1 commit and passes on its own. The brief said not to rewrite history; the amend touched only the developer's own unpushed commit.
- Gates: developer pass · tester pass · reviewer re-check requested · QA re-verify requested · PM merge waiting
- Open findings: Q1 and Q3 marked fixed by the developer, to be confirmed.
- Decisions: none
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: M1-1 needs the copyright holder name from the PM; P1 (example settings) needs the PM's answer.
- Not verified by the developer (browser only): the columns at 699, 700 and 701 px; the whole placeholder showing; the 320 px layout with the wider search box.

## 2026-12-07 — M1-10 Report accessibility — QA report
- Changed: QA checked the page in Chrome 158 (headless, real key and mouse events) on `fix/report-accessibility` (code at 7fd3b71) and committed evidence (31de4c8): section "M1-10" in `docs/qa/M1.md`, 20 screenshots `docs/qa/M1/screens/M1-10-*.png`, video `qa-artifacts/M1-10/M1-10-keyboard-flow.webm` (built from screenshots after each real key press). Result: 9 of 10 criteria pass, all automated. M0 findings F1, F2, F3 and F4 are closed. Page width is 320 px at 320 px on typical, long-title, real, one-job and zero-job pages. PM check steps: nothing.
- Gates: developer open (fixing Q1, Q3) · tester pass · reviewer approve (re-check of the small fixes to follow) · QA fail on criterion 7 · PM merge waiting
- Open findings: Q1 Minor — at exactly 700 px wide the "Stack match" and "Posted" columns are still hidden (`max-width:700px`; the spec says they show at 700 px and wider); the rule is older than this item. Q3 Minor — the placeholder is clipped in the 220 px search box. Q4 Info — the "New" header sits a few pixels higher than the button headers. Q5 Info — the count reads "Showing 1 of 1 roles".
- Decisions: lead corrected the spec's focus-order line (QA Q2): the table scroll area comes before the header buttons because it contains them. To be reported to the PM. No risk accepted by the PM.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: M1-1 needs the copyright holder name from the PM; P1 (example settings) needs the PM's answer.
- Not observed by QA: a live screen reader (the accessibility tree was checked instead; `aria-sort` was verified as an attribute after real key presses, the tree views did not list it); an automated scan (none installed); real Windows high contrast, Safari, Firefox, devices (forced colours emulated in Chrome only: box and tick visible).

## 2026-12-07 — M1-10 Report accessibility — reviewer re-check
- Changed: reviewer verdict on `fix/report-accessibility`: approve. Check command observed: 402 passed. R1 fixed: in headless Chromium the long-title page is 320 px wide at 320 px (425 px before), with the table scrolling inside its box. R2 fixed: placeholder measured 4.59:1 light and 6.93:1 dark. The count guard still writes the first real change. The three regression tests fail on the code before the fixes. The change to the tester's harness is additive only. Security 0 findings; privacy no issues.
- Gates: developer pass · tester pass · reviewer approve · QA open · PM merge waiting
- Open findings: none. Reviewer notes for QA in a real browser: whether the sort change is announced, whether the table is read as "Roles", and the custom checkboxes in forced-colors mode.
- Decisions: none. No risk accepted by the PM.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: M1-1 needs the copyright holder name from the PM; P1 (example settings) needs the PM's answer.

## 2026-12-07 — M1-10 Report accessibility — developer report (fixes for R1, R2 and note N1)
- Changed: developer (dispatched at effort high) fixed R1 (commit 6595c86: the table scroll box is positioned, so the hidden link text stays inside it), R2 (12926c5: placeholder text uses the muted colour, 4.59:1 light and 6.93:1 dark) and note N1 (da38644: the count text is written only when it changes). 4 new tests; first failing run against the old code 3 failed; final 402 passed. No existing test deleted or weakened; the tester's node harness gained a write counter (additive).
- Gates: developer pass · tester pass · reviewer re-check requested · QA not started · PM merge waiting
- Open findings: R1 and R2 marked fixed by the developer, to be confirmed by the reviewer.
- Decisions: none
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: M1-1 needs the copyright holder name from the PM; P1 (example settings) needs the PM's answer.
- Not verified by the developer (browser only): the real page width at 320 px with a long unbroken title; the rendered placeholder colour; screen-reader behaviour of the count.

## 2026-12-07 — M1-10 Report accessibility — reviewer report (Mode: branch)
- Changed: reviewer verdict on `fix/report-accessibility`: block, for one finding. Check command observed: 398 passed. Only the two expected test expectations changed; other test files untouched. Security 0 findings; privacy no issues. F1, F2, F3 and C3 addressed as far as a code review can tell; F4 partly. The lead's three decisions (empty row with zero jobs, sort order, custom checkboxes) were reviewed and kept. Escalation: the developer is dispatched again one effort level higher (high) for the fixes, as the item failed a review round.
- Gates: developer open (fixing R1, R2) · tester pass · reviewer block · QA not started · PM merge waiting
- Open findings: R1 Medium — at 320 px a long unbroken role title makes the whole page scroll sideways (measured 425 px wide), because the hidden "(opens in a new tab)" text is positioned against the page, not the table's scroll box; fix `.tw{position:relative}`; criterion 7 and QA F4 not met until fixed. R2 Low — the placeholder text has no colour set, so the browser default gives 4.41:1 light and 3.8:1 dark; fix `input::placeholder` with `--mut`.
- Decisions: none. No risk accepted by the PM. Basic accessibility is never deferred, so R1 is fixed now, not planned.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: M1-1 needs the copyright holder name from the PM; P1 (example settings) needs the PM's answer.
- Reviewer notes for QA: count line may be chatty for screen readers (rewritten on every keystroke); the sort change may not be announced by VoiceOver through `aria-sort` alone; check forced-colors mode for the custom checkboxes; check the table is read as "Roles"; use a long unbroken title at 320 px. Notes for the PM: with zero roles the message says "Clear the search or untick the filters" although there is nothing to clear; the count reads "Showing 1 of 1 roles". Older issues seen, not regressions: salary sorts as text; Greenhouse fills "Posted" from the last-updated date; after sorting, only a reload returns to new-first.

## 2026-12-07 — M1-10 Report accessibility — tester report, lead decisions, developer follow-up
- Changed: tester added 57 tests in `tests/test_report_accessibility_edges.py` (commit 4ee5345), 21 of them running the page's inline script under `node` with a small DOM stub; all pass; suite 396. Against the old code 54 of the 57 fail; five mutants of the new code were all caught. No bugs found. Two questions raised, both decided by the lead as refinements inside the approved spec: (Q1) with zero jobs the empty message now shows without JavaScript; (Q2) column sorting is a consistent order: numbers before text, numbers by value, text by `localeCompare`, empty cells as text. Developer built both (commit c56b5c4): 2 new tests, first failing run 3 failed, final 398 passed. Two existing test expectations changed because the sort decision reverses them: `test_sort_compares_as_a_number_only_when_the_whole_cell_is_a_number` (developer's) and the tester's year-only test, renamed `test_year_only_cell_is_numeric_and_sorts_before_full_dates_which_stay_text`.
- Gates: developer pass · tester pass · reviewer open · QA not started · PM merge waiting
- Open findings: none
- Decisions: none by the PM. Lead accepted one side effect: a "Posted" cell holding only a year would sort before full dates; the tool never writes such a cell (dates are written as YYYY-MM-DD or left empty).
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: M1-1 needs the copyright holder name from the PM; P1 (example settings) needs the PM's answer.
- Browser-only gaps the tester named for QA: real focus rings and Enter/Space on the header buttons; hover; real 320 px reflow and 200% zoom; screen-reader announcements; target sizes. Close to the limit: muted text on the tinted NEW row is 4.55:1 in light mode.

## 2026-12-07 — M1-10 Report accessibility — developer report
- Changed: developer built M1-10 on `fix/report-accessibility` (commit 865c635), inside `write_html` only. Header buttons with `aria-sort` and arrows; visible "Search roles" label; "New" header; `--ctl` border colour (light #78716c, dark #a8a29e); focus outlines; count line as a polite live region; empty-table row; "Filters" region; table caption and a focusable scroll container; link suffix for screen readers; whole-cell number rule for sorting. 19 new tests in `tests/test_report_accessibility.py`; first failing run 15 failed, 4 passed; final 339 passed. No existing test changed.
- Gates: developer pass · tester open · reviewer not started · QA not started · PM merge waiting
- Open findings: none new.
- Decisions: none
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: M1-1 needs the copyright holder name from the PM; P1 (example settings) needs the PM's answer.
- Deviation from the spec: native checkboxes cannot take the `--ctl` border, so the developer drew custom checkboxes (`appearance:none`) with a tick mark; QA checks the look.
- Not verified by the developer (browser only): real sorting, `aria-sort` changes, focus after sorting, count updates, the empty row, the 320 px layout, screen-reader reading. pytest checks the generated markup, styles and script text only.

## 2026-12-07 — M1-10 Report accessibility — UI spec approved
- Changed: the PM approved `docs/ui/report-accessibility.md` as written, including the proposed date sort for the "Posted" column (reviewer note C3) and the proposed copy. Spec status set to approved. Developer briefed on `fix/report-accessibility`.
- Gates: developer open · tester not started · reviewer not started · QA not started · PM merge waiting
- Open findings: QA F1, F2, F3 (Major) and F4 (Minor) from `docs/qa/M0.md`; reviewer C3 (Low), now in this item.
- Decisions: PM said (2026-12-07): "Approve spec", in answer to "Do you approve the report accessibility spec as written?" No risk accepted by the PM.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: M1-1 needs the copyright holder name from the PM; P1 (example settings) needs the PM's answer.

## 2026-12-07 — M1-10 Report accessibility — design stage
- Changed: size small (one module, no new data store, integration, trust boundary or personal data). The item has a screen, so the lead wrote a UI spec: `docs/ui/report-accessibility.md` (states matrix, breakpoints including 320 px, accessibility notes, copy, tokens). Branch `fix/report-accessibility` created. The spec proposes including the date sort for the "Posted" column (reviewer note C3), because the sort code is rewritten anyway. Design note and deck: n/a — small item. Privacy: n/a — no personal data.
- Gates: developer not started (waiting for the PM to approve the UI spec) · tester not started · reviewer not started · QA not started · PM merge waiting
- Open findings: QA F1, F2, F3 (Major) and F4 (Minor) from `docs/qa/M0.md`, to be closed by this item.
- Decisions: none yet. The PM is asked to approve the UI spec.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: the UI spec needs the PM's approval; M1-1 needs the copyright holder name; P1 (example settings) needs the PM's answer.

## 2026-12-07 — M1-7 Wrong-board fix — merge approved and merged
- Changed: the PM approved the merge. `fix/board-outage` merged into `main` with `git merge --no-ff` (local only; nothing pushed). Box M1-7 ticked. Check command on main after the merge: 320 passed. Reviewer finding C1 (Medium) is closed.
- Gates: developer pass · tester pass · reviewer approve with notes · QA pass · PM merge approved
- Open findings: R1 (M1-9), R2 (M1-4), R3 (M3 note), all Low. Remaining Medium: C2 (M1-6, due 2026-12-13).
- Decisions: PM said (2026-12-07): "Approve merge", in answer to "Do you approve merging the wrong-board fix into main locally?" No risk accepted by the PM.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: M1-1 needs the copyright holder name from the PM; P1 (example settings) needs the PM's answer.

## 2026-12-07 — M1-7 Wrong-board fix — QA report
- Changed: QA checked the real command on `fix/board-outage` (code at 8d8ac8d) and committed evidence (0d429c3): `docs/qa/M1.md` section M1-7 and [screenshot removed at M1-13 (D8)]. Result: 5 of 5 criteria pass, all automated, plus 3 extra checks. Failures were staged with a local stand-in server on 127.0.0.1 and a wrapper that only changes where requests go (pasted in the evidence); retry sleeps were switched off in the wrapper. Saved board + 503: cache checksum identical before and after, three requests to the saved board only. Full live scan: 113 matching roles from 39 of 43 companies, the same four not found as on 2026-12-06, no temporary errors. No video: terminal output. PM check steps: nothing.
- Gates: developer pass · tester pass · reviewer approve with notes · QA pass · PM merge waiting
- Open findings: reviewer R1, R2, R3 (Low, in the plan). QA F1 = R3; F3 = R2; F4 = R1; F2 Low, older than this item: the last line of a run prints the report's full local path (terminal only; nothing is written to a file). Noted with QA F5 from M0 under M3.
- Decisions: none. No risk accepted by the PM.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: M1-1 needs the copyright holder name from the PM; P1 (example settings) needs the PM's answer.
- Not observed by QA: a real provider outage; real retry timing; Docker (the item changes only `scraper.py`).

## 2026-12-07 — M1-7 Wrong-board fix — reviewer report (Mode: branch)
- Changed: reviewer verdict on `fix/board-outage`: approve with notes. Check command observed: 320 passed. C1 confirmed fixed; the reviewer could not construct a counter-example (the only cache write is reached only when nothing failed). Regression evidence: against `main`'s `scraper.py`, 80 of the 103 new tests fail, including the criterion 4 test. Exactly one existing test expectation changed, as the lead's decision requires. The reviewer checked live, one request per system: Greenhouse, Lever (both hosts), Ashby and Workable all answer an unknown board with HTTP 404, so treating an unreadable reply as a failure does not stop discovery. The lead placed the three Low findings in the plan: R1 (end-of-run wording for the other groups) → M1-9; R2 (discovery keeps calling after a failure) → M1-4; R3 (no retry on an unreadable reply) → M3 notes.
- Gates: developer pass · tester pass · reviewer approve with notes · QA open · PM merge waiting
- Open findings: 3 Low (R1, R2, R3), placed in the plan. Security 0. Privacy no issues.
- Decisions: none. No risk accepted by the PM.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: M1-1 needs the copyright holder name from the PM; P1 (example settings) needs the PM's answer.
- Trade-offs the reviewer noted in the lead's design: a board made private for good (401/403) shows as a temporary error on every run; steady rate limiting on one system can stop a new company from being discovered that run.

## 2026-12-07 — M1-7 Wrong-board fix — tester report, lead decision, developer follow-up
- Changed: tester added 63 tests in `tests/test_board_outage_edges.py` (commit cda54e4); all pass; suite 305. Five of six mutants of the new code were caught; the sixth was an equivalent mutant (a redundant condition in the Lever code). The tester raised a question: a saved board answering 200 with valid JSON of the wrong shape was treated as "not found", so discovery could still move the company. Lead's design decision (inside criterion 1, "unreadable reply"): a 200 reply that cannot be read as a board is a failed request, for saved boards, pinned boards and discovery guesses; `{"jobs": []}` and `{"jobs": null}` stay a board with 0 roles (M1-4). Developer built it (commit e7e82d7): 15 new test cases, first failing run 13 failed, final 320 passed. One existing test changed because the decision reverses its expectation: `test_lever_first_host_wrong_shape_then_second_host_hit` (tester's file) now expects a failure.
- Gates: developer pass · tester pass · reviewer open · QA not started · PM merge waiting
- Open findings: none
- Decisions: none by the PM. The design decision above is the lead's.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: M1-1 needs the copyright holder name from the PM; P1 (example settings) needs the PM's answer.
- Not verified yet: whether any of the four live job systems answers an unknown board with 200 and an odd shape instead of 404; that would block discovery. QA checks this with a live scan.

## 2026-12-07 — M1-7 Wrong-board fix — developer report
- Changed: size small (one module, no new data store, integration, trust boundary or personal data). Developer built M1-7 on `fix/board-outage` (commit a055f16). `get_json` raises `FetchFailed` for 5xx, 429 after retries, network errors and unreadable replies, and returns "not found" for 404, 400 and 410. A saved or pinned board that fails is reported as a temporary error; the saved board is kept and no other job system is tried. In discovery, a hit after any temporary failure is not accepted or saved. Lever's two hosts follow the same rule. The cache file is written only when its content changed. The end-of-run output lists "not found" and "temporary error" companies separately. 25 new tests in `tests/test_board_outage.py`; first failing run 17 failed, 8 passed; final 242 passed. No existing test changed.
- Gates: developer pass · tester open · reviewer not started · QA not started · PM merge waiting
- Open findings: none new. C1 marked fixed by the developer, to be confirmed by the reviewer.
- Decisions: none
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: M1-1 needs the copyright holder name from the PM; P1 (example settings) needs the PM's answer.
- Not verified by the developer: nothing run against live job boards. Noted behaviours: a board that always returns unreadable data shows as "temporary"; once one guess fails during discovery, the company stays a temporary error for that run.

## 2026-12-07 — M0-1 Baseline — merge approved and merged
- Changed: the PM approved the merge. `feat/baseline` merged into `main` with `git merge --no-ff` (local only; nothing pushed). Box M0-1 ticked in `docs/PLAN.md`. Check command on main after the merge: 217 passed.
- Gates: developer pass · tester pass · reviewer approve with notes · QA pass (accessibility findings placed in M1-10) · PM merge approved
- Open findings: carried into Milestone 1: C1 Medium (M1-7), C2 Medium (M1-6), QA F1 to F3 Major (M1-10), and the Low and Minor notes in the plan.
- Decisions: PM said (2026-12-07): "Approve merge", in answer to "Do you approve merging the baseline into main locally?" The PM chose to merge now, with the accessibility fixes as M1-10 before anything is published. No risk accepted by the PM.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: M1-1 needs the copyright holder name from the PM; P1 (example settings) needs the PM's answer.

## 2026-12-06 — M0-1 Baseline — QA report
- Changed: QA checked the real tool on `feat/baseline` (code at e4c9cf3) and committed evidence (333034e): `docs/qa/M0.md` and 10 screenshots in `docs/qa/M0/screens/`. Result: 7 of 7 criteria pass, all automated; A7 passes with notes. Real full scan: 113 matching roles from 39 of 43 companies, 4 not found. Docker image rebuilt and run with the README mounts. Report page checked in a browser. No video: a command-line tool and a static page, covered by screenshots and logs. PM check steps: nothing.
- Gates: developer pass · tester pass · reviewer approve with notes · QA pass (accessibility: fail, 3 Major, placed in M1-10) · PM merge waiting
- Open findings: 2 Medium with dated tasks (C1, C2); 14 Low or cleanup from the reviewer; QA F1 to F3 Major (accessibility of the report page: headers not reachable by keyboard, search box has no name, search box border contrast 1.2:1) → M1-10; QA F4 to F8 Minor → M3 notes; 1 question for the PM (P1).
- Decisions: none. No risk accepted by the PM. The lead asks the PM whether to merge the baseline now, with the accessibility fixes as M1-10 before anything is published, or to fix them first.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: M1-1 needs the copyright holder name from the PM; P1 needs the PM's answer.
- Not observed by QA: a fresh `pip install` from the README; a full scan inside Docker (only `--company` runs); root-owned mounts on Linux; a live screen reader; light-scheme screenshots (contrast computed instead); the empty-field crash on live data (unit tests only).

## 2026-12-06 — M0-1 Baseline — reviewer re-check
- Changed: reviewer re-checked at 9cc83d9 and gave the verdict approve with notes. C1 and C2 have dated tasks (M1-7 and M1-6, developer, due 2026-12-13). Check command observed: 217 passed. Two record gaps the reviewer named are corrected: "pin the base image" added to M1-9; the Low count in the entry below corrected from 15 to 14.
- Gates: developer pass · tester pass · reviewer approve with notes · QA open · PM merge waiting
- Open findings: 2 Medium with dated tasks (C1, C2), 14 Low or cleanup placed in the plan, 1 question for the PM (P1).
- Decisions: none. No risk accepted by the PM.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: M1-1 needs the copyright holder name from the PM; P1 needs the PM's answer.

## 2026-12-06 — M0-1 Baseline — reviewer report (Mode: branch)
- Changed: reviewer verdict on `feat/baseline`: block, changing to approve with notes once C1 and C2 each have a dated plan task. The reviewer confirmed F1 to F8 are fixed and that no test was weakened (the test files are identical between 43d922b and d02a1f0). Check command observed: 217 passed. The lead added the tasks: C1 → M1-7 (owner developer, due 2026-12-13); C2 → M1-6 (owner developer, due 2026-12-13). Low findings were placed in the plan: S1 → M1-8; D3 and S2 → M1-2; C6 → M1-3; C5 → M1-6; R1 and D2 → M1-9; C3, C4, C7, C8, C9, C10 and D1 → M3 notes.
- Gates: developer pass · tester pass · reviewer block, re-check requested · QA not started · PM merge waiting
- Open findings: 2 Medium (C1 a temporary failure can move a company to another company's board and save it; C2 a run with `--all` marks every role as seen), 14 Low or cleanup, 1 question for the PM (P1). Security: S1 Low (CSV formula injection), S2 Low (workflow supply chain and token scope). No secrets found in files or history.
- Decisions: none. P1 goes to the PM: the example settings (the old personal search profile) may show the PM's own search; options are keep them or use a neutral example profile.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: M1-1 needs the copyright holder name from the PM.
- Reviewer notes on known items: M1-4 and M1-5 are worse than first described (C1 makes a wrong board stick; a published report shares its web address with the owner's other GitHub Pages sites).

## 2026-12-06 — M0-1 Baseline — developer report (fixes for F1 to F8)
- Changed: developer fixed F1 to F8 on `feat/baseline` (commit d02a1f0). New helpers `text()`, `dicts()`, `obj()` and `lever_salary()` in `scraper.py`; malformed job entries are skipped; a company whose reply still fails is listed under problems and the run continues; config positions go through `parse_positions`. Suite: 217 passed, 0 failed. No tests were deleted or weakened; the developer added none because the tester's 26 failing tests cover each change.
- Gates: developer pass · tester pass (all tester tests now pass) · reviewer open · QA not started · PM merge waiting
- Open findings: none (F1 to F8 fixed in d02a1f0, to be confirmed by the reviewer)
- Decisions: none
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: M1-1 needs the copyright holder name from the PM.
- Not verified by the developer: nothing was run against live job boards. QA covers that.

## 2026-12-06 — M0-1 Baseline — tester report
- Changed: tester added `tests/test_baseline_edges.py` on `feat/baseline` (commit 43d922b): 209 new test cases, offline. Suite result: 191 passing, 26 failing. All 26 failures are real faults (F1 to F8). The tester also ran three mutants of the new code; the tests caught each one.
- Gates: developer open (fixing F1 to F8) · tester findings open · reviewer not started · QA not started · PM merge waiting
- Open findings: 3 high, 2 medium, 3 low.
  - F1 high: one malformed job entry aborts the whole run; no report is written.
  - F2 high: a null entry inside a job list crashes the fetcher.
  - F3 high: `"jobs": null` crashes Greenhouse, Ashby and Workable.
  - F4 medium: a number where text is expected crashes the fetchers.
  - F5 medium: Lever `salaryRange` with a null currency or a text minimum crashes.
  - F6 low: a string where an object is expected (`location`, `compensation`) crashes.
  - F7 low: `positions: backend` as one string in `config.yaml` is read letter by letter.
  - F8 low: positions in `config.yaml` with stray spaces never match.
- Decisions: none
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: M1-1 needs the copyright holder name from the PM.
- Gaps the tester named: CSV formula injection (a title starting with `=`) has no stated expected behaviour; network failures were not tested.

## 2026-12-06 — M1 "Safe to publish" — PM decisions D1 to D6
- Changed: the PM answered the lead's question "Do you approve the Milestone 1 deck with my recommended options?" The recommended options were those on slide 8 of `docs/slides/m1-public-release.html`. Git repository created for this project with a GitHub noreply commit identity (project-only setting; the global git settings are unchanged).
- Gates: n/a — decision entry
- Open findings: none
- Decisions: PM said (2026-12-06): "Approve as recommended". This gives: D1 licence MIT (the holder name is still needed from the PM); D2 a GitHub noreply address for this project only; D3 option A, an optional private override file; D4 publish the team files; D5 run the gates on the baseline work (the lead runs tester, reviewer and QA); D6 deck approved. No risk was accepted.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: M1-1 needs the copyright holder name from the PM.

## 2026-12-06 — M1 "Safe to publish" — Plan stage, PM update sent
- Changed: team setup written (`CLAUDE.md`); plan written (`docs/PLAN.md`) with M0 baseline, M1 (six small items), M2 and M3 outlines and one Later line; deck written (`docs/slides/m1-public-release.html`, 8 slides; the "Data and privacy" slide is removed because the tool handles no personal data). Sizes: all M1 items small (one module, no new data store, integration, trust boundary or personal data). The deck exists because this is a new milestone plan.
- Gates: developer not started · tester not started · reviewer not started · QA not started · PM merge n/a — nothing to merge yet
- Open findings: none from a role. Known faults carried into M1 as items: empty job boards count as found (M1-4); "seen" history saved before the reports (M1-6); report links not limited to web links (M1-5).
- Decisions: none made yet. Waiting on the PM for D1 to D6 in `docs/PLAN.md`.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead: the project is not a git repository and the commit identity is undecided (D2); the deck is not approved (D6). The PM can unblock both. No developer brief until then.

## 2026-12-06 — M0 baseline — work done before the team process started
- Changed: crash fix for empty fields from job boards; `positions` list in `config.yaml` with `--positions` and `POSITIONS`; `Dockerfile` and `.dockerignore`; README sections for positions, Docker and hosting; personal wording removed. Evidence at the time: 8 automated tests passed; a live scan of 43 companies wrote both reports (113 matching roles, 38 companies read, 5 not found); the Docker image built and ran one scan.
- Gates: developer n/a — done in the PM's session, outside the roles · tester not run · reviewer not run · QA not run · PM merge n/a — no repository yet
- Open findings: none recorded; the work has not been reviewed.
- Decisions: none. D5 asks the PM whether to run reviewer and QA on this work or accept the risk.
- Blockers: Developer none · Tester none · Reviewer none · QA none · Marketer none · Lead none
