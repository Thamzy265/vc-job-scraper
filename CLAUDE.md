# vc-job-scraper

A single-file Python tool (`scraper.py`) that reads public job-board APIs
(Greenhouse, Lever, Ashby, Workable), filters and scores roles, and writes
`output/report.html` and `output/jobs.csv`. Settings live in `config.yaml` and
`companies.yaml`. It runs locally, in Docker, or on GitHub Actions.

## Team setup

- Plan: `docs/PLAN.md` (with a "Later" section)
- Status log: `docs/status.md`
- QA evidence: `docs/qa/<milestone>.md`, screenshots in `docs/qa/<milestone>/screens/`
- Videos and traces: `qa-artifacts/` (git-ignored)
- Design notes: `docs/design/` · ADRs: `docs/adr/` · UI specs: `docs/ui/` · Slides: `docs/slides/`
- Marketing: `docs/marketing/`
- Check command: `python -m pytest -q` (run from the project root, in a virtual environment with `requirements-dev.txt` installed)
- Real-flow check for QA: `python scraper.py --company gocardless`, then open `output/report.html`; and the Docker commands in the README
- End-to-end tools: none needed for the command line; Playwright only for checks on the generated `report.html`
- Project phase: `MVP`
- Privacy regions: UK + EU. The tool handles no personal data (public job adverts only).
- Approved tools: project `.venv` updated to the minimums in `requirements.txt` — `.venv/bin/pip install -r requirements-dev.txt` — approved 2026-12-22. Docker and Python 3.12 were already on the machine.
- `docs/index.html` is written by the daily workflow for GitHub Pages (on the scheduled run only where the repository variable `DAILY_SCAN` is `true`, and on every manual "Run workflow"). Do not edit it by hand.
