-- Phase 4 indicators migration
-- Applied automatically by the Strategy Lab Store migration mechanism

-- custom_indicators stores indicator registry entries and provenance
CREATE TABLE IF NOT EXISTS custom_indicators (
    id TEXT PRIMARY KEY,
    slug TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    fidelity TEXT NOT NULL DEFAULT 'approximate',
    status TEXT NOT NULL DEFAULT 'draft',
    source_url TEXT,
    license_note TEXT,
    market TEXT,
    timeframe TEXT,
    description TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- indicator_versions stores immutable versioned definitions and parameters
CREATE TABLE IF NOT EXISTS indicator_versions (
    id TEXT PRIMARY KEY,
    indicator_id TEXT NOT NULL REFERENCES custom_indicators(id) ON DELETE CASCADE,
    version INTEGER NOT NULL,
    fidelity TEXT NOT NULL DEFAULT 'approximate',
    status TEXT NOT NULL DEFAULT 'draft',
    parameters JSON NOT NULL,
    formula_spec JSON NOT NULL,
    open_questions JSON NOT NULL,
    evidence_refs JSON NOT NULL,
    overlay_schema JSON NOT NULL,
    notes TEXT,
    created_at TEXT NOT NULL,
    UNIQUE(indicator_id, version)
);

-- indicator_signals stores computed or reference signals with explicit confirmation times
CREATE TABLE IF NOT EXISTS indicator_signals (
    id TEXT PRIMARY KEY,
    indicator_version_id TEXT NOT NULL REFERENCES indicator_versions(id) ON DELETE CASCADE,
    origin TEXT NOT NULL DEFAULT 'computed',
    symbol TEXT NOT NULL,
    timeframe TEXT NOT NULL,
    bar_time TEXT NOT NULL,
    confirmed_at TEXT NOT NULL,
    direction TEXT NOT NULL,
    signal_kind TEXT NOT NULL,
    price REAL NOT NULL,
    invalidated_at TEXT,
    invalidation_reason TEXT,
    metadata JSON NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_indicator_versions_indicator
    ON indicator_versions(indicator_id, version);
CREATE INDEX IF NOT EXISTS idx_indicator_signals_version
    ON indicator_signals(indicator_version_id, symbol, timeframe, confirmed_at);

INSERT INTO _meta (key, value) VALUES ('schema_version', '4')
    ON CONFLICT(key) DO UPDATE SET value = '4';
