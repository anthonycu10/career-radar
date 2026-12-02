# Career Radar

A static GitHub Pages dashboard at `https://anthonycu10.github.io/career-radar/`. Designed for Bay Area analytics, BI, reporting, and analytics engineering opportunities using a candidate-owned, resume-derived skill profile.

## Daily updates

`.github/workflows/job-search-daily.yml` runs once daily (UTC cron), or manually from **GitHub → Actions → Daily career radar refresh → Run workflow**. It parses:

1. [Jobright's 2026 new-grad data analysis GitHub list](https://github.com/jobright-ai/2026-Data-Analysis-New-Grad) using public README Markdown.
2. [a16z portfolio jobs](https://jobs.a16z.com/jobs) via its public Getro search backend (when accessible); on failures the last successful results are preserved.
3. Indexed [Greenhouse postings](https://job-boards.greenhouse.io) using targeted queries through Serper, a third-party Google Search API; **requires `SERPER_API_KEY`** as a GitHub Actions repository secret. Without the key, Google discovery is marked unavailable and a manual search link is included on the site.

**Set up Google discovery:** GitHub repository → Settings → Secrets and variables → Actions → New repository secret → `SERPER_API_KEY`. Create a key at https://serper.dev/ (may have usage charges/limits). Never commit secrets or a full resume. Scans only update public `data/jobs.json`; they never read or sync browser-private application data.

**Data quality:** A source can fail or be rate-limited. Partial/failed feeds retain recent previously found jobs (for up to 45 days) rather than clearing everything. The per-source health indicator reveals failures. A listing is a lead; click the employer site to verify before applying. `first_seen` is when this radar first observed it, **not** the published date. Jobright listings may link to Jobright rather than directly to employers. a16z and search coverage are bounded, not exhaustive.

## Ranking

`scripts/collect.py` scores jobs with interpretable rules: title alignment, Bay Area location/remote fit, SQL, Python, R, BI/dashboarding, data modeling, automation, business operations, revenue/finance analytics, and explicit experience requirements. Scores are heuristic relevance indicators, **not hiring odds or confirmed eligibility**. Roles that explicitly demand 4–5+ years receive a substantial experience penalty. If a posting has little detail, it receives lower confidence. Profile summarizes user-provided resume work and projects; it avoids publishing exact commission figures or private recruiter conversations.

## Application tracker privacy

All application statuses, recruiter names, follow-ups and notes are stored in browser `localStorage`, not GitHub. Use **Export backup** and **Import backup** to preserve/transfer them; data will not sync between devices and clearing the site storage can erase notes. Don't enter information you want automatically synced across machines. Source seed roles are unverified historical discussions and **are not** counted as live jobs.

## Local test

```bash
pip install -r requirements.txt
python scripts/collect.py
python -m http.server 8000
# Open http://localhost:8000/
```

For initial testing without Internet access, `python -m unittest discover -s scripts -p 'test_*.py'` checks parser and scoring. Enable GitHub Pages in the new career-radar repository: Settings → Pages → Source → GitHub Actions.
