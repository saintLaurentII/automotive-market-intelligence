# Architecture

```mermaid
flowchart LR
    Browser["React / Vite browser"] --> API["FastAPI API"]
    API --> DB[("SQLite or PostgreSQL")]
    Scheduler["APScheduler or Render cron"] --> DB
    Worker["Background worker"] --> DB
    Worker --> Bee["ScrapingBee"]
    Bee --> Sites["Listing websites"]
    Worker --> Groq["Groq"]
    Worker --> SMTP["SMTP server"]
```

1. The API validates the search against `storage/catalog.yaml`, saves it and puts a job in the database.
2. The worker polls for pending jobs and runs the enabled scrapers. Source pages and details are processed progressively; data is saved rather than waiting for every source to finish.
3. The pipeline applies certain numeric hard filters, scores the remaining listings with a language model, saves match reports and associates qualifying listings with the search. Cross-source duplicate detection is heuristic.
4. A first run enriches available listings. Subsequent runs compare observed IDs against previously enriched IDs and primarily enrich new listings. This reduces repeated detail and model calls, but still fetches search pages and is not guaranteed to capture every update to an existing listing.
5. Market statistics and notification emails are produced after a run. The scheduler/cron only enqueues work: it does not replace the worker.

## Code map

| Path | Responsibility |
| --- | --- |
| `main.py`, `api/`, `schemas/` | FastAPI application, routes and request/response models |
| `frontend/` | React web interface |
| `services/`, `domain/` | Application services and domain models |
| `workers/`, `scripts/` | Job execution, scheduler and cron entry points |
| `scrapers/` | Source-specific URL construction, fetching and extraction |
| `pipeline/` | Matching, market context and email |
| `storage/` | Catalog, repositories, SQLite/PostgreSQL adapters and schemas |
| `assistant/` | Experimental CLI-oriented code, not connected to the web application |
| `render.yaml` | Example Render Blueprint |

The database stores users, search requests, jobs, listings, match reports, search/listing links and seen IDs. SQLite's schema is created when its database file does not exist; PostgreSQL uses `schema_pg.sql`. `CREATE TABLE IF NOT EXISTS` does not migrate an existing schema: no migration framework is configured.

## Operational limitations

The queue uses a database poll followed by a separate claim update; it is not safe to assume atomic claims with several workers. Use one worker. A partial source failure may still produce a completed job and mark listings stale; stale does not mean sold. Some errors are caught per listing. The initial workflow can return before marking the first run complete if no qualifying reports are found. These areas need additional design and tests before any production deployment.
