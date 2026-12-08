CREATE TABLE IF NOT EXISTS inspection (
    inspection_id TEXT PRIMARY KEY,
    factory_id TEXT NOT NULL,
    inspected_on TEXT NOT NULL,
    outcome TEXT NOT NULL CHECK (outcome IN ('clear', 'suspected', 'confirmed')),
    recorded_on TEXT NOT NULL,
    source_file TEXT NOT NULL,
    source_line INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS inspection_factory_date ON inspection (factory_id, inspected_on DESC);
CREATE TABLE IF NOT EXISTS inspection_file (
    digest TEXT PRIMARY KEY,
    source_file TEXT NOT NULL,
    recorded_on TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS inspection_reject (
    digest TEXT NOT NULL REFERENCES inspection_file,
    source_line INTEGER NOT NULL,
    reason TEXT NOT NULL,
    record TEXT NOT NULL,
    PRIMARY KEY (digest, source_line)
);
CREATE TABLE IF NOT EXISTS labour_cache (
    address TEXT PRIMARY KEY,
    checked_on TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('matched', 'unmatched', 'unavailable')),
    refreshed_on TEXT,
    prevalence REAL CHECK (prevalence BETWEEN 0 AND 1000),
    payload TEXT
);
CREATE TABLE IF NOT EXISTS batch (
    snapshot_date TEXT PRIMARY KEY,
    published_at TEXT NOT NULL,
    factory_count INTEGER NOT NULL,
    missing_address_count INTEGER NOT NULL,
    labour_configured INTEGER NOT NULL CHECK (labour_configured IN (0, 1)),
    labour_unavailable_count INTEGER NOT NULL,
    labour_unmatched_count INTEGER NOT NULL,
    inspection_file_count INTEGER NOT NULL,
    inspection_reject_count INTEGER NOT NULL,
    latest_inspection_date TEXT
);
CREATE TABLE IF NOT EXISTS factory_risk (
    snapshot_date TEXT NOT NULL REFERENCES batch ON DELETE CASCADE,
    factory_id TEXT NOT NULL,
    supplier_id TEXT NOT NULL,
    score INTEGER CHECK (score BETWEEN 0 AND 100),
    labour_score INTEGER CHECK (labour_score BETWEEN 0 AND 100),
    labour_refreshed_on TEXT,
    inspection_id TEXT REFERENCES inspection,
    PRIMARY KEY (snapshot_date, factory_id)
);
CREATE TABLE IF NOT EXISTS supplier_risk (
    snapshot_date TEXT NOT NULL REFERENCES batch ON DELETE CASCADE,
    supplier_id TEXT NOT NULL,
    supplier_name TEXT NOT NULL,
    score INTEGER CHECK (score BETWEEN 0 AND 100),
    flagged INTEGER NOT NULL CHECK (flagged IN (0, 1)),
    factory_count INTEGER NOT NULL,
    scored_factories INTEGER NOT NULL CHECK (scored_factories BETWEEN 0 AND factory_count),
    exposed_toys INTEGER NOT NULL,
    annual_units_exposed INTEGER NOT NULL,
    annual_retail_value_cents INTEGER NOT NULL,
    exposed_finishers INTEGER NOT NULL,
    finisher_hold_value_cents INTEGER NOT NULL,
    CHECK (finisher_hold_value_cents >= annual_retail_value_cents),
    PRIMARY KEY (snapshot_date, supplier_id)
);
CREATE TABLE IF NOT EXISTS toy_risk (
    snapshot_date TEXT NOT NULL REFERENCES batch ON DELETE CASCADE,
    finisher_id TEXT NOT NULL,
    toy_id TEXT NOT NULL,
    toy_name TEXT NOT NULL,
    score INTEGER CHECK (score BETWEEN 0 AND 100),
    supplier_count INTEGER NOT NULL,
    unknown_suppliers INTEGER NOT NULL CHECK (unknown_suppliers BETWEEN 0 AND supplier_count),
    flagged_suppliers INTEGER NOT NULL CHECK (flagged_suppliers BETWEEN 0 AND supplier_count),
    elevated_suppliers INTEGER NOT NULL CHECK (elevated_suppliers BETWEEN 0 AND supplier_count),
    annual_units INTEGER NOT NULL,
    annual_retail_value_cents INTEGER NOT NULL,
    PRIMARY KEY (snapshot_date, finisher_id, toy_id)
);
CREATE TABLE IF NOT EXISTS toy_supplier (
    snapshot_date TEXT NOT NULL,
    finisher_id TEXT NOT NULL,
    toy_id TEXT NOT NULL,
    supplier_id TEXT NOT NULL,
    PRIMARY KEY (snapshot_date, finisher_id, toy_id, supplier_id),
    FOREIGN KEY (snapshot_date, finisher_id, toy_id) REFERENCES toy_risk ON DELETE CASCADE,
    FOREIGN KEY (snapshot_date, supplier_id) REFERENCES supplier_risk ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS toy_supplier_by_supplier ON toy_supplier (snapshot_date, supplier_id);
CREATE INDEX IF NOT EXISTS supplier_risk_history ON supplier_risk (supplier_id, snapshot_date DESC);
CREATE INDEX IF NOT EXISTS toy_risk_history ON toy_risk (finisher_id, toy_id, snapshot_date DESC);
CREATE INDEX IF NOT EXISTS factory_risk_supplier ON factory_risk (snapshot_date, supplier_id);
