# Automotive Market Intelligence

**A personal, experimental web application for monitoring vehicle listings and putting them into market context.** Built independently, from the initial idea to the current application, over approximately one year.

[Version française](README.fr.md) · [Architecture](docs/architecture.md)  [Project history](docs/project-history.md) · [Demo Video](https://github.com/user-attachments/assets/403c0571-20e8-4738-afb7-9b0fdb26dfea)


> **Status:** an archived, unmaintained prototype. This is not a production-ready service. Listing sites and external APIs can change or become unavailable.

![Vehicle listing analysis with a relevance score and market indicators](assets/screenshot.jpeg)

*Screenshot provided by the author; the interface and indicators may differ from the current code.*

## The idea

Finding a specific used car can mean repeating the same searches on several websites, reading long descriptions and deciding whether an asking price is competitive. This application automates part of that work: define a search once, monitor supported sources, and receive a selection of relevant ads together with indicative market comparisons.

For example, someone looking for a Porsche 911 with a particular finish, budget, mileage and equipment can create a search. The application attempts to find matching ads, assigns a relevance score and explains its assessment. It can compare an ad's asking price with the median price in the collected comparison set. A seller can use that context as one input when thinking about an asking price, but there is **no dedicated vehicle valuation or selling workflow**.

These are decision aids, not guarantees: verify the original ad, vehicle condition, provenance and price yourself.

### What this adds to a conventional listing platform

The value is in combining these capabilities in one workflow, rather than claiming that each is unavailable on every listing site:

- **Multi-source monitoring:** one search can monitor several enabled sites, bringing matching results together instead of requiring a separate search on each platform.
- **More nuanced matching with AI:** beyond the filters a source provides, the model interprets the listing against free-text requirements and preferences, such as a specific finish or equipment, and produces a score and explanation. Its interpretation can be wrong or limited by missing information.
- **Market indicators:** the number of collected comparable ads, their median asking price, an ad's percentage difference from that median and, when available, an estimated average time online for ads no longer observed help put a price in context. These indicators describe the collected sample, not the entire market.
- **Email alerts:** recurring searches can send a selection of qualifying new listings by email, subject to the chosen score threshold and working SMTP configuration.

## Features and scope

| Capability | Current implementation |
| --- | --- |
| Accounts | Registration, login, JWT authentication, account profile and administrator role |
| Searches | Create, edit, activate/deactivate and delete searches; catalog-based make/model selection |
| Criteria | Budget, mileage, year, horsepower, gearbox, fuel, finish, exterior color, required and desirable equipment; actual support varies by source |
| Sources | Leboncoin, La Centrale and AutoScout24 adapters; `ACTIVE_SOURCES` controls which run. The sample configuration enables Leboncoin and AutoScout24 |
| AI matching | Numeric hard filters and an LLM-generated 0–100 relevance score and explanation. Required equipment and finish are interpreted by the model, not independently guaranteed |
| Market context | Median asking price and price difference for collected comparable ads; an approximate duration based on previously observed ads that disappear |
| Monitoring | Scheduled searches, observed-ID tracking, heuristic cross-source deduplication and a background job queue |
| Alerts | Email with up to 10 high-scoring ads for a run when SMTP is configured |
| Administration | Basic queue and running-worker display |

The supplied catalog currently contains **Porsche and McLaren** models, not the whole automotive market. The web form defaults to France; country support varies by adapter (AutoScout24 contains mappings for several European countries). The separate `assistant/` code is an experimental command-line concept and is **not** an integrated web chatbot.

The first run enriches listings; follow-up runs try to enrich only newly observed listings. This can reduce repeated requests and model usage, but results, updates and cost savings are not guaranteed. Missing data, site changes, duplicate detection or model errors can affect results. A disappeared ad is **not proof of a sale**; the comparison set may include inactive ads and is not a representative market index.

## Supported sources

The application currently implements **exactly three sources**:

1. **Leboncoin** — `leboncoin`
2. **La Centrale** — `lacentrale`
3. **AutoScout24** — `autoscout24`

`ACTIVE_SOURCES` selects which of these adapters run. The supplied `.env.example` enables Leboncoin and AutoScout24 only; set `ACTIVE_SOURCES=leboncoin,lacentrale,autoscout24` to enable all three.

Other sources can be added, but they are **not supported just by adding their name to the configuration or catalog**. They require a source-specific scraper, registration in the worker's `_get_scrapers` function in [`workers/jobs.py`](workers/jobs.py), catalog mappings where applicable, and testing.

**Ongoing maintenance is necessary:** listing sites can change their page structure, source code or access mechanisms, breaking extraction or search URLs. Scrapers must be monitored, retested and adapted regularly; this archived project is not actively maintained.

> **La Centrale warning:** in the project's experience, scraping La Centrale is more complex, slower and more expensive than scraping Leboncoin or AutoScout24. Its adapter uses JavaScript rendering and a stealth proxy through ScrapingBee. Actual duration and charges depend on requests, retries and current provider pricing; check consumption before enabling recurring searches.

## Vehicle catalog

[`storage/catalog.yaml`](storage/catalog.yaml) is the application's manually maintained reference for searchable makes and models. It is not a database of listings: it defines the choices offered in the search form and the identifiers used to express a model on each supported site.

Each top-level key is a make; `models` lists its models by `name`. For each model, `sources` can contain a site-specific `slug`: the value expected by that site's search URL. For example, this is an existing entry:

```yaml
porsche:
  models:
    - name: "911"
      sources:
        leboncoin:
          slug: "PORSCHE_911"
        lacentrale:
          slug: "PORSCHE:911"
        autoscout24:
          slug: "porsche/911"
```

In practice:

1. The frontend obtains the make and model choices from the catalog API; the backend checks that the selected make and model exist before creating a search.
2. The Leboncoin and La Centrale scrapers look up their respective slugs when building a search URL. A missing slug does **not** disable a source: Leboncoin omits its make/model filters, while La Centrale falls back to the make, potentially producing a broader search.
3. AutoScout24 slugs are present in some entries, but the current AutoScout24 URL builder **does not use them**: it constructs the path from the make and model names instead. Their presence does not guarantee a working search on that source.

To add a vehicle, add the make and model and the appropriate source identifiers using the same structure. Check each site's current identifiers and test the resulting searches: changing the catalog alone does not ensure that an adapter supports a vehicle. Only sources enabled through `ACTIVE_SOURCES` run. After editing the file, restart the worker so the scraper modules reload it.

## How it works

```mermaid
flowchart LR
    User["Web interface"] --> API["FastAPI"]
    API --> DB[("SQLite / PostgreSQL")]
    Scheduler["Scheduler / cron"] --> DB
    Worker["Worker"] --> DB
    Worker --> ScrapingBee --> Sites["Listing sites"]
    Worker --> Groq
    Worker --> SMTP["Email"]
```

The API queues each search; a separate worker fetches and processes ads, stores results and sends alerts. The scheduler periodically queues active searches. See [architecture](docs/architecture.md) for the flow and caveats.

## Requirements and costs

- Python with support for `zoneinfo` and modern type annotations; the current local checks used Python **3.15**. Other versions, including 3.13, have not been verified for this release.
- Node.js and npm for the React/Vite frontend; the local build used Node **24**.
- A [ScrapingBee](https://www.scrapingbee.com/) account and API key, and a [Groq](https://groq.com/) API key for actual searches. Availability, model names, quotas and pricing can change.
- An SMTP account for alert emails; SQLite needs no separate database service. PostgreSQL and a hosting provider are optional.
- Network access to the external services and target sites. Requests, retries, rendering/proxies, model calls, email and hosting may cost money. There is **no reliable fixed cost per search**: check current provider prices and monitor usage before running recurring searches.

## Run locally

Commands below assume the repository root as the working directory. Start with a new, empty SQLite database; this repository does not include migrations.

1. Create a Python virtual environment and install dependencies:

   ```sh
   python -m venv .venv
   # Windows PowerShell
   .\.venv\Scripts\Activate.ps1
   # macOS/Linux instead: source .venv/bin/activate
   python -m pip install -r requirements.txt
   ```

2. Copy `.env.example` to `.env`. Fill in `JWT_SECRET_KEY` and `ADMIN_SETUP_TOKEN` with independent long random values, plus `GROQ_API_KEY`, `SCRAPINGBEE_API_KEY` and SMTP credentials. A random value can be generated with `python -c "import secrets; print(secrets.token_urlsafe(32))"`. Never commit or share the resulting values.

   Leave `DATABASE_URL` empty for SQLite. Keep `CLEANUP_DB_ON_START=false`: setting it to true **deletes the local database on API startup**. Adjust `ACTIVE_SOURCES` as needed and set `FRONTEND_URL=http://localhost:5173`.

3. Start the API from the root, in one terminal:

   ```sh
   python -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
   ```

   The API initializes a new database and, with `SCHEDULER_ENABLED=true`, starts its scheduler. API docs are at <http://localhost:8000/docs> and the health endpoint at <http://localhost:8000/health>.

4. In a second terminal, with the same environment activated and from the root, start **one** worker:

   ```sh
   python -m workers.worker
   ```

5. In a third terminal:

   ```sh
   cd frontend
   npm ci
   npm run dev
   ```

   Open <http://localhost:5173>, register, and create a search. Vite proxies `/api` to port 8000. Without a worker jobs remain pending; without working provider credentials a search cannot complete.

An administrator is optional for ordinary use. To create the first one, use the `POST /api/v1/auth/admin/setup` operation in `/docs` with the configured `ADMIN_SETUP_TOKEN`, an email and password. The token is currently sent as a **query parameter**; only use it over a trusted connection, avoid exposing request URLs in logs, and rotate/disable it after setup. Never use an empty setup token.

## Configuration

Values come from environment variables or the root `.env`; `.env.example` is a template, not a set of usable credentials. The frontend's `VITE_API_URL` is a build-time variable and is separate from backend configuration.

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL`, `DB_PATH`, `SCHEMA_PATH` | PostgreSQL connection URL, or SQLite file path and schema path |
| `CLEANUP_DB_ON_START`, `TEST_MODE` | Optional destructive SQLite reset; test-mode database selection |
| `JWT_SECRET_KEY`, `JWT_ALGORITHM`, `JWT_EXPIRATION_MINUTES`, `ADMIN_SETUP_TOKEN` | Authentication and initial admin setup |
| `GROQ_API_KEY`, `GROQ_MODEL` | Model credentials and model selection |
| `SCRAPINGBEE_API_KEY`, `SCRAPINGBEE_ENDPOINT`, `SCRAPINGBEE_MAX_CONCURRENCY` | Fetching service and concurrency |
| `ACTIVE_SOURCES` | Comma-separated `leboncoin`, `lacentrale`, `autoscout24` |
| `SCHEDULER_ENABLED`, `SCHEDULE_CHECKER_INTERVAL_MINUTES`, `SEARCH_RESCHEDULE_INTERVAL_MINUTES`, `CLEANUP_ORPHANED_LISTINGS_INTERVAL_MINUTES` | Scheduler enablement and cadence |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_USE_TLS`, `SMTP_FROM_EMAIL` | Email transport; TLS uses implicit TLS on port 465 and STARTTLS on other ports |
| `FRONTEND_URL` | Allowed frontend origin and optional link in alert emails |
| `DEFAULT_SEARCH_LIMIT`, `MAX_LISTINGS_LIMIT`, `LOG_LEVEL` | Default account quota, optional per-scraper limit and logging |
| `APP_ENV`, `DEBUG`, `LOG_FORMAT` | Stored settings; not all change runtime behavior |
| `VITE_API_URL` | API origin for the frontend build; leave unset for the local Vite proxy |

On [Render](https://render.com/), [render.yaml](render.yaml) is an example Blueprint with an API, one worker, two cron jobs, a static frontend and PostgreSQL. Supply secrets and actual frontend/backend origins in the Render dashboard; disable the in-process scheduler when using crons. Plans, service names and costs are examples and must be checked against the provider's current offerings. This deployment has not been validated as part of this release.

## API and tests

The API is under `/api/v1`: `auth`, `users`, `admin`, `queue`, `catalog`, `searches` and `listings`. The generated `/docs` describes actual methods and request schemas. A search creates a pending job; results are available after processing. Authentication uses a bearer JWT.

```sh
python -m pip install -r requirements-dev.txt
python -m pytest -q
cd frontend
npm ci
npm run build
```

The focused tests run offline with synthetic data; they do not prove live scraping, email delivery or deployment. The existing npm dependency tree reported audit vulnerabilities in the local check; review and update dependencies before exposure.

## Limitations and responsible use

- This prototype has not undergone a security audit. It has no production-readiness guarantee, robust multi-worker claiming or automatic database migrations. Partial scraper failures and other workflow edge cases can yield incomplete or misleading results; see [architecture](docs/architecture.md).
- Scores and extraction are probabilistic; numeric filters do not cover every field and missing values may pass. Do not treat the score as an appraisal or financial advice.
- Check each site's applicable terms, robots policy and law before collecting data. The MIT license covers this project's code, **not** third-party listings, logos or permission to scrape. Handle personal data in accordance with applicable privacy laws, including GDPR where relevant. Educational intent alone does not grant permission.
- The project is no longer actively developed. There is no committed roadmap, support promise or guarantee of availability.

## License

[MIT](LICENSE). The project was created for educational and personal use; MIT also permits commercial reuse.
