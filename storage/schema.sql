CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL UNIQUE,
    hashed_pwd TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'user' CHECK(role IN ('user','admin')),
    search_limit INTEGER,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK(is_active IN (0,1)),
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS search_requests (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK(is_active IN (0,1)),
    job_id TEXT,  -- id du job de scraping associé
    brand TEXT,
    model TEXT,
    trims TEXT,
    price_max_eur INTEGER,
    mileage_max_km INTEGER,
    year_min INTEGER,
    year_max INTEGER,
    horsepower_min INTEGER,
    horsepower_max INTEGER,
    gearbox TEXT,
    color_ext TEXT,
    color_int TEXT,
    fuel TEXT,
    countries TEXT,
    must_have_text TEXT,
    nice_to_have TEXT,
    threshold_notify INTEGER,
    first_run_completed INTEGER NOT NULL DEFAULT 0 CHECK(first_run_completed IN (0,1)),
    market_tension TEXT,
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS scraping_job (
    job_id TEXT PRIMARY KEY,
    search_request_id TEXT NOT NULL,
    source TEXT NOT NULL,              -- "lacentrale" | "leboncoin" | ...
    status TEXT NOT NULL,              -- "pending" | "running" | "completed" | "failed"
    started_at TEXT,
    completed_at TEXT,
    error_message TEXT,
    claimed_by TEXT,                   -- worker instance ID
    retry_count INTEGER DEFAULT 0,     -- pour retry logic
    created_at TEXT DEFAULT (datetime('now')),

    FOREIGN KEY (search_request_id) REFERENCES search_requests(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS listings (
    ad_id TEXT PRIMARY KEY, 
    title TEXT,
    source TEXT,
    href TEXT UNIQUE,
    image_url TEXT,
    brand TEXT,
    model TEXT,
    trims TEXT,
    price_eur INTEGER,
    mileage_km INTEGER,
    year INTEGER,
    horse_power_ch INTEGER,
    gearbox TEXT,
    color_ext TEXT,
    color_int TEXT,
    energy TEXT,
    location TEXT,
    pub_date TEXT,
    description TEXT,
    is_pro INTEGER,                    -- 0/1, null si non-dealer
    company_name TEXT,                 -- nom du concessionnaire si is_pro=1
    first_seen TEXT,          -- première fois que l'annonce a été vue
    last_seen TEXT,           -- dernière fois que l'annonce a été vue
    is_active INTEGER NOT NULL DEFAULT 1 CHECK(is_active IN (0,1)),  -- 0 si l'annonce n'est plus disponible
    inactive_at TEXT                   -- timestamp quand l'annonce a été marquée comme inactive
);


CREATE TABLE IF NOT EXISTS match_reports (
    ad_id TEXT NOT NULL,
    search_request_id TEXT NOT NULL,
    ad_title TEXT,
    passed_hard_filters INTEGER NOT NULL DEFAULT 0 CHECK(passed_hard_filters IN (0,1)),
    hard_fail_reasons TEXT,
    trim_ok INTEGER DEFAULT 0 CHECK(trim_ok IN (0,1)),
    score INTEGER,
    explanation TEXT,
    extracted TEXT,
    market_context TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),

    PRIMARY KEY (ad_id, search_request_id),

    FOREIGN KEY (ad_id) REFERENCES listings(ad_id) ON DELETE CASCADE,
    FOREIGN KEY (search_request_id) REFERENCES search_requests(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS search_listings (
    search_request_id TEXT NOT NULL,
    ad_id TEXT NOT NULL,
    user_id INTEGER NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),

    PRIMARY KEY (search_request_id, ad_id),

    FOREIGN KEY (search_request_id) REFERENCES search_requests(id) ON DELETE CASCADE,
    FOREIGN KEY (ad_id) REFERENCES listings(ad_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS "search_seen_ad_ids" (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    search_request_id VARCHAR(255) NOT NULL,
    ad_id VARCHAR(255) NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(search_request_id, ad_id),
    FOREIGN KEY(search_request_id) REFERENCES search_requests(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS ix_search_listings_user_id ON search_listings(user_id);
CREATE INDEX IF NOT EXISTS ix_search_listings_ad_id ON search_listings(ad_id);
CREATE INDEX IF NOT EXISTS ix_search_listings_search_request_id ON search_listings(search_request_id);
CREATE INDEX IF NOT EXISTS ix_search_listings_search_id ON search_listings(search_request_id, ad_id);
CREATE INDEX IF NOT EXISTS ix_search_requests_user_id ON search_requests(user_id);
CREATE INDEX IF NOT EXISTS ix_listings_last_seen ON listings(last_seen);
CREATE INDEX IF NOT EXISTS ix_listings_is_active ON listings(is_active);
CREATE INDEX IF NOT EXISTS ix_match_reports_search_request_id ON match_reports(search_request_id);
CREATE INDEX IF NOT EXISTS ix_match_reports_trim_ok ON match_reports(search_request_id, trim_ok);
CREATE INDEX IF NOT EXISTS ix_scraping_job_status_created ON scraping_job(status, created_at);
CREATE INDEX IF NOT EXISTS ix_scraping_job_search_request_id ON scraping_job(search_request_id);
CREATE INDEX IF NOT EXISTS ix_scraping_job_claimed_by ON scraping_job(claimed_by, status);