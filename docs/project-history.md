# Project history

This project was conceived and built independently over approximately one year. It began as a vehicle-listing scraper and evolved into an experimental web application for monitoring searches and supporting decisions.

The original implementation explored source-specific scraping, data extraction and AI matching. Later iterations added a catalog, persistent searches, market comparisons and notifications. A streaming pipeline replaced an approach that accumulated results in memory. Incremental follow-up runs were introduced to avoid repeatedly enriching already-seen ads and reduce external-service costs.

The application then acquired a FastAPI backend, a React interface and a deployment layout with PostgreSQL, scheduled tasks and a separate worker. The original working name was Laner; **Automotive Market Intelligence** describes its purpose for public presentation. This account describes the project's evolution, not a promise that every experiment became a finished feature.
