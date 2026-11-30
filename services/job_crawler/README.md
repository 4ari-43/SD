# Comprehensive Remote Job Crawler

A modular Python remote job crawler that collects listings from multiple free public APIs and RSS/Atom seed feeds, filters out expired opportunities, flags unknown deadlines, and stores deduplicated records in a persistent SQLite database (`data/jobs.db`).

## Sources & Seed Feeds

All built-in sources use free, public, no-auth endpoints:

- **JSON APIs**:
  - **Remote OK** (`https://remoteok.com/api`)
  - **Remotive** (`https://remotive.com/api/remote-jobs`)
  - **Arbeitnow** (`https://www.arbeitnow.com/api/job-board-api`) — remote-filtered
  - **Jobicy** (`https://jobicy.com/api/v2/remote-jobs`)
  - **Himalayas** (`https://himalayas.app/jobs/api?limit=50`) — includes `expiryDate`
  - **The Muse** (`https://www.themuse.com/api/public/jobs?location=Flexible%20%2F%20Remote&page=0`)
  - **Working Nomads** (`https://www.workingnomads.com/api/exposed_jobs/`)
- **RSS / Atom Seed Feeds**:
  - **We Work Remotely** (All, Programming, DevOps/Sysadmin, Design, Product feeds)
  - **Hacker News Jobs** (`https://hnrss.org/jobs`)
  - Any additional RSS/Atom feed via `--rss-url`

## Key Capabilities

- **Deadline Extraction & Expiry Filtering**: Parses structured expiry fields (`expiryDate`, `deadline`, `validThrough`) and deadline phrases in descriptions (`Application deadline: ...`, `Apply by ...`). Expired jobs are filtered out before storage and purged from `data/jobs.db` on each run; jobs without a known deadline are retained and flagged with `deadline_status="unknown"`.
- **Persistent SQLite Database (`data/jobs.db`)**:
  - Indexed on `source`, `application_deadline`, `deadline_status`, `posted_at`, `first_seen_at`, `apply_url`, and `company`.
  - Enforces `UNIQUE(source, external_id)` deduplication and updates existing records when salary, deadline, or description changes, while preserving `first_seen_at`.
  - Records every crawl execution in the `crawl_runs` table.
- **Automatic 15–20 Minute Execution**: Defaults to a **15-minute (`900`s)** periodic interval in built-in loop mode, and includes `systemd` timer (`deploy/job-crawler.timer`) and `cron` configurations.
- **Modular Architecture**: Implement `JobSource` in `job_crawler/sources/base.py` or add an `RSSSeed` entry in `job_crawler/sources/registry.py` to integrate new sources.

## Setup

Run these commands from `services/job_crawler`:

```bash
cd services/job_crawler
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Usage

Run from `services/job_crawler`:

### Run a Single Crawl

```bash
python3 main.py --once
```

### Run Automatically Every 15 Minutes (Built-In Loop)

```bash
python3 main.py --interval 900
```

### Filter by Tags, Specific Sources, or Extra RSS Seeds

```bash
python3 main.py --once --tags python,backend
python3 main.py --once --sources remoteok,himalayas,remotive
python3 main.py --once --rss-url https://example.com/remote-jobs.rss
```

### View Database Statistics

```bash
python3 main.py --stats
```

## Scheduling (Every 15–20 Minutes)

### Option 1: systemd User Timer (Linux)

```bash
mkdir -p ~/.config/systemd/user
cp deploy/job-crawler.service deploy/job-crawler.timer ~/.config/systemd/user/
# Update WorkingDirectory in ~/.config/systemd/user/job-crawler.service to your services/job_crawler directory path
systemctl --user daemon-reload
systemctl --user enable --now job-crawler.timer
```

### Option 2: Cron

```cron
*/15 * * * * "/path/to/repo/services/job_crawler/scripts/run_crawler.sh" >> "/path/to/repo/services/job_crawler/data/cron.log" 2>&1
```

## Running Tests

From `services/job_crawler`:

```bash
python3 -m unittest discover -s tests -v
```
