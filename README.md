# Pathfinder

Pathfinder searches live job and internship listings from public APIs and RSS feeds. Filter by location, work mode, field, posting date, or compensation, then open a listing to find its source and application links. The Scholarships page has an empty state while a live feed is unavailable.

## Run on Windows

Use Node.js 22.18+, Python 3.11+, and PowerShell 7. Extract OpenSearch so that `reports/search/opensearch-3.1.0/bin/opensearch.bat` exists, or pass `-OpenSearchHome` to the startup script for an existing installation. [OpenSearch 3.1.0 Windows ZIP](https://artifacts.opensearch.org/releases/bundle/opensearch/3.1.0/opensearch-3.1.0-windows-x64.zip) · [Official Windows installation guide](https://docs.opensearch.org/3.1/install-and-configure/install-opensearch/windows/)

From the repository root in Git Bash, run the following.

```bash
npm install
python -m pip install -r services/job_crawler/requirements.txt
pwsh.exe -NoProfile -File ./scripts/search/start-windows.ps1
npm run dev -- --webpack
```

From PowerShell 7, run `./scripts/search/start-windows.ps1` directly. Pass `-Python` to select a different Python executable.

The script starts OpenSearch on port `49134` and the SQLite pagination cache on port `8003`. On first run, it fetches real listings and checks the index before promoting it to the `opportunities` alias. Subsequent runs reuse that alias and start any stopped services. The crawler runs every 15 minutes in the background. Pass `-Once` to skip starting the background worker. The script sets the local service URLs in `.env.local` and uses `bm25` when no ranking mode is configured.

Once the script reports an active listing count and Next.js is ready, open [Pathfinder Jobs](http://localhost:3000/jobs). Check `infra/data/` for service logs and `services/job_crawler/data/crawler.log` for crawl and sync activity.

To check OpenSearch from Git Bash, run the following. A `green` or `yellow` status means the cluster is ready.

```bash
curl --fail http://127.0.0.1:49134/_cluster/health
```

## Crawler and search maintenance

SQLite stores crawler records and pending OpenSearch writes. Each sync retries pending changes and removes listings with expired deadlines. Listings with unknown deadlines remain available. The crawler checks Remotive every six hours and Jobicy every hour.

Run the following from the repository root.

```bash
python services/job_crawler/main.py --data-dir services/job_crawler/data --stats
python services/job_crawler/main.py --data-dir services/job_crawler/data --sync-only
npm run search:index -- status
```

Use `--once --sync` for a single crawl and sync. Use `--sources` to select feeds, `--tags` to filter the crawl, or `--rss-url` to add an RSS or Atom feed.

### Hybrid ranking

Install the inference dependencies in a Python 3.12 virtual environment. From the repository root in Git Bash, run the following once.

```bash
py -3.12 -m venv services/inference/.venv
services/inference/.venv/Scripts/python.exe -m pip install -r services/inference/requirements.txt
```

Run each service in its own terminal. The first launch downloads the embedding model.

```bash
INFERENCE_ROLE=online RERANK_ONNX_FILE='' services/inference/.venv/Scripts/python.exe \
  -m uvicorn main:app --app-dir services/inference --host 127.0.0.1 --port 8001
```

```bash
INFERENCE_ROLE=ingest services/inference/.venv/Scripts/python.exe \
  -m uvicorn main:app --app-dir services/inference --host 127.0.0.1 --port 8002
```

Set `INFERENCE_URL` and `INGEST_EMBED_URL` in `.env.local` using [`.env.example`](.env.example). Once both services respond at `/health`, run `npm run search:index -- backfill` to embed the indexed listings. Set `SEARCH_RANKING_MODE=hybrid` and restart Next.js. Rerun backfill for newly crawled listings.

## Development checks

```bash
npm run typecheck
npm run test:index
npm run test:search
npm run build -- --webpack
(cd services/job_crawler && python -m unittest discover -s tests -v)
```

The in-memory index suite runs without external services. To include the live OpenSearch integration test, run the following in Git Bash. The test creates and cleans up its own index.

```bash
SEARCH_INTEGRATION=1 OPENSEARCH_URL=http://127.0.0.1:49134 npm run test:search
```
