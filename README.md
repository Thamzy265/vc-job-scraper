# VC-backed startup job scraper

Finds engineering roles at VC-backed startups, filters them for your stack and
location, ranks them, and flags what's new since the last run.

Most VC portfolio job boards (Index Ventures, Balderton, Atomico…) collect
listings from the companies' own job systems. This tool skips the middleman
and reads those systems directly through their public JSON APIs. That's
faster, more reliable than scraping web pages, and nothing breaks when a VC
redesigns its site.

| Job system | Public endpoint used |
|---|---|
| Greenhouse | `boards-api.greenhouse.io/v1/boards/<slug>/jobs` |
| Lever      | `api.lever.co/v0/postings/<slug>` (plus the EU host) |
| Ashby      | `api.ashbyhq.com/posting-api/job-board/<slug>` |
| Workable   | `apply.workable.com/api/v1/widget/accounts/<slug>` |

## Quick start

You need Python 3.12.

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python scraper.py
```

If you installed the tool before, run `pip install -r requirements.txt` again
after each update: the file names the lowest safe version of each package, and
pip then replaces an older one that is already installed.

Then open `output/report.html`. It's a sortable, searchable table, with
"new only" and "remote only" toggles. `output/jobs.csv` holds the same data. Text that could be read as a spreadsheet formula (it starts with `=`, `+`, `-`, `@`, a tab or a carriage return, or has one of those after a `;`, a `,`, a tab or a line break) gets an apostrophe at that point (at the start of the cell, or straight after the `;`, `,`, tab or line break), so the spreadsheet shows it as text; the apostrophe stays visible in the cell.

Other options:

```bash
python scraper.py --company monzo   # scan one company (good for checking a slug)
python scraper.py --all             # turn off filters to see every role (does not mark roles as seen)
pip install -r requirements-dev.txt # once, to add pytest
python -m pytest -q                 # offline tests
```

## Choosing your positions

The positions you want are a plain list. A role is kept when its title
contains at least one entry (case-insensitive, whole words or phrases).

Set them in your own settings file (see "Your own settings" below):

```yaml
positions:
  - mobile developer
  - backend
  - full stack
```

Or override the list for a single run, without editing any file:

```bash
python scraper.py --positions "mobile developer" backend "full stack"
POSITIONS="mobile developer, backend" python scraper.py
```

The command-line flag wins over the environment variable, which wins over
the settings files.

Two more settings narrow the list. Put them in your own settings file too:

- `min_score` hides roles that score less than this number (see "How it
  decides" for the points). The shipped value is `2`; `0` shows every role
  that passes the other filters.
- The location filter keeps a role when its location contains a word from
  `include_locations` (for example `london`, `uk`, `remote europe`). A word
  from `exclude_locations` (for example `new york`) drops the role, unless an
  `include_locations` word is also on it: when a role lists several places
  ("London or New York"), one good place is enough. An included word does not
  count inside an excluded phrase of the same length or longer: with `new south
  wales` excluded, "Sydney, New South Wales" is not a hit for `wales`. "U.K."
  counts as `uk`. Only the first 10,000 characters of a location are read.

  A role that names no place at all ("Remote", "Hybrid", "Anywhere", or nothing)
  is kept while `accept_unspecified_remote` is `true` and the role is remote,
  unless one of its words is in `exclude_locations` (for example `hybrid`).
  "Remote - Brazil" names a place, so it is judged as Brazil and left out. The
  same goes for a remote role that names a town that is not on your list
  ("Remote - Leeds"): add the town to `include_locations` to keep it.
  "IN", "ON" and "OR" in capitals after another word are read as a state or
  province (Ontario, Indiana, Oregon) when no other word follows them, only
  spaces and then a sign or the end ("Remote - ON", "Remote (IN)", "Remote,
  OR", "Remote ON"), so those roles are left out too. A "-" or "/" with a
  word right after it counts as a word that follows ("ON-SITE", "OR/HYBRID"),
  so "REMOTE OR HYBRID", "HYBRID / ON-SITE", "Hybrid (IN-OFFICE)" and
  "REMOTE/OR/HYBRID" still name no place, as do "Remote in" and "On site".

## Your own settings

`config.yaml` and `companies.yaml` are neutral examples that ship with the
tool. Keep your own settings in two optional files next to them, so that
updating the tool never clashes with your changes:

| Your file | Shipped file | How the two combine |
|---|---|---|
| `config.local.yaml` | `config.yaml` | Each top-level key you set replaces that key as a whole. Keys you leave out keep the shipped value. |
| `companies.local.yaml` | `companies.yaml` | Your `companies` list replaces the shipped list. |

There is no deep merge. If you set `stack`, the shipped `stack` is gone, so
list every technology you want. The same goes for `weights`, where a weight
you leave out counts as 0.

```yaml
# config.local.yaml
positions: [mobile developer, backend]
home_locations: [edinburgh, remote]
```

```yaml
# companies.local.yaml
companies:
  - name: GoCardless
  - name: Monzo
```

- Both files are ignored by git. Start from a copy of the shipped file and
  delete what you do not need.
- Every run prints one line saying which files it used, for example
  `Settings: config.yaml + config.local.yaml, companies.yaml`.
- A file that is empty is ignored. A file that is not valid, or that has a
  value of the wrong type (for example a number where a list belongs), stops
  the run with one line naming the file and the key. Where a list is expected,
  a single value counts as a list of one. A company `slug` must be text, so
  quote one made of digits (`slug: "0123"`).
- `--positions` and `POSITIONS` still win over both files.
- `--config FILE` uses that file instead of `config.local.yaml`. It is laid over
  the shipped `config.yaml` the same way, so a file with only `positions` is
  enough: every key it leaves out keeps the shipped value. `--companies FILE`
  uses exactly that list, with no other file added. Neither looks for a local
  file beside the named one.
- With Docker, mount only the files you have, next to the built-in ones:
  `-v "$PWD/config.local.yaml:/app/config.local.yaml:ro"` (same for
  `companies.local.yaml`). If you mount a file that does not exist, Docker
  creates a folder of that name (on Linux, owned by root). The tool then says
  so: delete that folder, then run again. To refuse that in the first place, use
  `--mount type=bind,src="$PWD/config.local.yaml",dst=/app/config.local.yaml,readonly`
  instead, which stops with an error when the file is missing.
- On GitHub Actions the run starts from a fresh copy of your fork, so ignored
  files are not there. Either edit `config.yaml` and `companies.yaml` in your
  fork (updates from this repo may then need merging by hand), or commit the
  local files with `git add -f config.local.yaml companies.local.yaml`. The
  workflow runs `python scraper.py` from the repository root and picks them up.
  Either way, the settings are committed, so a public fork shows them to everyone.

## How it decides

1. **Finds the board.** From a company name it tries each job system with a
   few slug guesses, then caches the hit in `state/ats_cache.json`. Companies
   it can't find are listed at the end of the run. Pin those in
   `companies.yaml` (that file explains how).
   While searching, boards with no open roles are skipped. A board you pin,
   or one already saved, is still accepted when it has no roles. A company
   where only an empty board was found is listed at the end of the run with
   that board named, so you can pin it if it is the right one.
2. **Filters** on job title (engineer, developer, mobile…; no sales,
   junior, ML or management roles) and location (UK, "Remote UK",
   EMEA/Europe, or plain "Remote"; US-only and APAC-only roles are dropped).
   The shipped lists are examples; set your own.
3. **Scores** each role:

   | Signal | Points |
   |---|---|
   | Each stack match (Python, TypeScript, Postgres…) | +2 |
   | Senior, Lead, Staff, Principal or Founding in the title | +4 |
   | Full stack, backend or platform in the title | +5 |
   | London or remote (your home locations) | +4 |
   | Remote | +3 |
   | Salary listed | +1 |

4. **Tracks** every role it has shown you in `state/seen.json`, so the next run
   marks only fresh ones as **NEW**. The history is saved only after the report
   is written, and a run with `--all` does not record anything as seen.

You can change any of this in your own settings (see above).

## Growing the company list

`companies.yaml` is a short example list of well-known companies. Put your own
list in `companies.local.yaml`. The best way to add more:

- Go to a VC board such as Index Ventures "Startup Jobs", Balderton's careers
  portal, Atomico, LocalGlobe or Seedcamp.
- Filter for engineering plus remote or UK, and add each company name you see.

Discovery handles the rest.

One catch: a slug guess can land on a *different* company with the same name
(for example, a generic word like "Nothing"). If a company's results look
wrong, pin its `ats` and `slug`.

## Run it with Docker

```bash
docker build -t vc-job-scraper .
mkdir -p output state
docker run --rm -v "$PWD/output:/app/output" -v "$PWD/state:/app/state" vc-job-scraper
```

Create the two folders yourself first (the `mkdir` line). If Docker creates
them, on Linux they belong to root and the scraper cannot write to them. The
image runs as a normal user (id 1000), not root. On Linux with a different user
id, add `--user "$(id -u):$(id -g)"` to the `docker run` line.

If the folders, or the files inside them, already belong to root (made by Docker,
or by an older version of the image), the scraper stops at the start with a
one-line message naming the folder or file. Fix it with
`sudo chown -R "$(id -u):$(id -g)" output state`.

The two mounts keep the report and the "already seen" history on your
machine between runs. Anything after the image name is passed to the scraper:

```bash
docker run --rm -v "$PWD/output:/app/output" -v "$PWD/state:/app/state" \
  vc-job-scraper --positions "mobile developer" backend
```

To use your own settings without rebuilding, mount only the files you have
next to the built-in ones: `-v "$PWD/config.local.yaml:/app/config.local.yaml:ro"`
(same for `companies.local.yaml`). Do not mount a file that does not exist:
Docker would create a folder in its place (see "Your own settings").

## Hosting: your own server or GitHub

You choose where the daily scan runs. Both options are supported, and a scan
takes a few minutes.

| | Your own PC or server | GitHub Actions |
|---|---|---|
| Setup | Docker (or Python) plus one cron entry | Make your own copy of the repo, enable Actions, and turn the daily run on |
| Cost | Free on a machine you already have | Free for this workload |
| Privacy | Results stay on your machine; the job boards see the company names you scan | Results are committed to the repo (public if the repo is public). A Pages site is public even when the repo is private |
| Needs a machine switched on | Yes, at the scheduled time | No |
| Read the report on your phone | Only if you serve the `output/` folder yourself | Yes, through GitHub Pages (which makes the report public) |

Pick your own server if you want your search to stay private, or use GitHub
with a new private repository and no Pages (see "Keeping a search private on
GitHub" below). Pick GitHub with Pages if you want it to run with nothing to
maintain and a report you can open on your phone, and you do not mind that the
report is public.

### Option 1: your own PC or server

Your results stay on your machine. The tool does ask the public job boards
(Greenhouse, Lever, Ashby and Workable) about each company in your list, so
those boards see the company names, and your internet address as usual. Your
positions, your settings and the results are never sent anywhere. Add a cron entry (`crontab -e`) that runs it
each morning:

```
17 6 * * * cd /path/to/vc-job-scraper && mkdir -p output state && docker run --rm -v "$PWD/output:/app/output" -v "$PWD/state:/app/state" vc-job-scraper
```

The machine has to be switched on at that time. Without Docker, use
`cd /path/to/vc-job-scraper && .venv/bin/python scraper.py` as the command.

### Option 2: GitHub Actions

1. Make your own copy of this repo: fork it, or create a new repository and
   push a copy of the code there. Before you choose, read "Keeping a search
   private on GitHub" below: a fork of a public repository is public.
2. Set up your search. Either edit `config.yaml` and `companies.yaml` in your
   fork, or commit your own `config.local.yaml` and `companies.local.yaml` with
   `git add -f` (see "Your own settings").
3. Open the **Actions** tab and enable workflows (a green button on that
   page). GitHub turns workflows off on forks until you do this.
4. Open **Actions → Daily job scan**. GitHub also disables scheduled workflows
   by default on a forked public repo. If a banner says the scheduled workflow
   is disabled, click **Enable workflow**.
5. To turn on the daily run, open **Settings → Secrets and variables →
   Actions → Variables**. Use the Variables tab, not Secrets. Click **New
   repository variable**, name it `DAILY_SCAN` and give it the value `true`.
   Until you do, the scheduled run does nothing.
6. With the variable set, the included `.github/workflows/daily.yml` runs every
   morning, commits the updated state, and publishes the report to
   `docs/index.html`.
7. To run it straight away, open the **Actions** tab, pick **Daily job scan**
   in the left list, and click **Run workflow**. A small panel opens: click
   the second green button in it (also called **Run workflow**). It works without the variable.
8. To read the report on your phone, wait until the first run has made
   `docs/index.html`. Then turn on **Settings → Pages → Deploy from branch →
   `main` / `docs`** (Pages on a private repo needs a paid plan). A GitHub
   Pages site is public even when its repository is private: anyone with the
   link can read the report. Skip this step if the search must stay private.

If a run fails (for example when no job board could be read), nothing is
committed, so the last published report stays as it was.

To tell that the daily run is on: open **Settings → Secrets and variables →
Actions → Variables** and check that `DAILY_SCAN` is there with the value
`true`. Then open **Actions → Daily job scan**: there should be no "disabled"
banner, and within a day or two a run should be listed there (GitHub can delay or drop
scheduled runs at busy times). When the
variable is off, a scheduled run shows as skipped on the Actions tab. That is
normal.

The run pushes its results to the branch it runs on. A rule on that branch
that requires pull requests, status checks or signed commits blocks the push,
and the run fails. A pull request is a change that someone has to approve before
it joins the branch; a status check is an automatic test that has to pass first;
a signed commit carries a cryptographic proof of who wrote it, which the
workflow's commits do not have. To fix it, run the daily scan on a branch without such a rule, or turn the
rule off, or exclude this branch from it. Rules that limit who can push
("Restrict updates", "Lock branch", "Restrict who can push") block it the same
way. If your ruleset offers it, you can instead add the Actions bot to the
rule's bypass list. Then run it again.

GitHub turns scheduled workflows off in public repos after 60 days without
repository activity. To turn it back on, open the **Actions** tab, pick
**Daily job scan**, and click the **Enable workflow** button.

It costs nothing for this workload: Actions minutes are free on public repos,
and a private repo on the free plan includes a monthly allowance (GitHub states
it as money, about 2,000 minutes). A daily run takes a few minutes.

### Keeping a search private on GitHub

- On a public repo the daily results and your settings files are visible to
  everyone.
- A fork of a public repository is public, and it cannot be made private: GitHub
  does not allow that.
- A GitHub Pages site is public even when its repository is private. Turning
  on Pages (step 8) publishes your report to anyone with the link.

To keep a search private, use Option 1, or create a new private repository
(not a fork), push a copy of this code to it, and leave Pages off. The scan
still runs and commits its results to the private repository. To read the
report, sign in to GitHub, download `docs/index.html` from the repository and
open it in your browser.

If your fork uses the GitHub workflow, run the tool locally in a separate clone:
the bot commits `output/` and `state/` files there, and they are tracked in the fork.

To turn the daily run off again, delete the `DAILY_SCAN` variable or set it to
`false`. The manual button still works.

## Updating the pinned packages

The daily workflow and the Docker image install from `requirements-lock.txt`, where every
package (including the ones `requests` and `PyYAML` pull in) is pinned to one version with
sha256 hashes, and pip refuses anything that doesn't match (`--require-hashes`). The files:

| File | Use |
|---|---|
| `requirements.txt` | The runtime packages you want, with loose minimums. Edit this one. |
| `requirements-lock.txt` | Generated from it. Used by the workflow and Docker. Don't edit by hand. |
| `requirements-dev.txt` | `requirements.txt` plus `pytest`, for running the tests. |

To regenerate the lock (it needs Python 3.12, so use `python3.12` or a virtual
environment made with it; nothing new to install; it asks pip to resolve and
PyPI for the file hashes, so it needs internet):

```bash
python3.12 scripts/lock.py
git diff requirements-lock.txt   # check the versions before you commit
```

The install line also has `--only-binary=:all:`, so pip only uses ready-built packages and never
builds one (a build would pull in tools that have no hashes). `scripts/lock.py` stops with an error
on any Python other than 3.12.

Dependabot opens one weekly pull request for all the pip updates. Before you merge it:

1. Check out its branch.
2. Run `python3.12 scripts/lock.py`. If `requirements-lock.txt` changed, commit it and push it back to the Dependabot branch. If nothing changed, merge as it is.
3. In a fresh virtual environment, check that the install works:

   ```bash
   python3.12 -m venv /tmp/lock-check
   /tmp/lock-check/bin/pip install --only-binary=:all: --require-hashes -r requirements-lock.txt
   ```

In a fork, Dependabot is off until you turn it on: in the repository
**Settings**, under **Advanced Security**, turn on **Dependabot version updates**.

## Notes

- Uses only public endpoints that the companies publish for their own careers
  pages. No logins, and no scraping of LinkedIn or the VC sites themselves.
- Runs 8 requests in parallel, with retries and back-off on rate limits.

## Licence

MIT — see [LICENSE](LICENSE).
