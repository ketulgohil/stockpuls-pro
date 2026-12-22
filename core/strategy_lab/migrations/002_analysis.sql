-- Phase 2 analysis migration
-- Run this explicitly after Phase 1 is working:
--   python -m core.strategy_lab.migration_upgrade
-- Or via the API: POST /analysis/migrations/run

-- analysis_jobs tracks each analysis processing job
CREATE TABLE IF NOT EXISTS analysis_jobs (
    id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued',
    error TEXT,
    retryable BOOLEAN NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    raw_output JSON,
    corrected_output JSON,
    source_timestamps JSON,
    uncertainty JSON,
    linked_source_id TEXT
);

-- transcripts stores full Whisper/OCR transcript evidence
CREATE TABLE IF NOT EXISTS transcripts (
    id INTEGER PRIMARY KEY,
    job_id TEXT NOT NULL REFERENCES analysis_jobs(id) ON DELETE CASCADE,
    source_id TEXT NOT NULL REFERENCES sources(id),
    language TEXT,
    text TEXT,
    segments JSON,
    created_at TEXT NOT NULL
);

-- frames stores selected frame evidence (screenshots, chart settings)
CREATE TABLE IF NOT EXISTS frames (
    id INTEGER PRIMARY KEY,
    job_id TEXT NOT NULL REFERENCES analysis_jobs(id) ON DELETE CASCADE,
    source_id TEXT NOT NULL REFERENCES sources(id),
    filename TEXT NOT NULL,
    timestamp_seconds REAL NOT NULL,
    description TEXT,
    created_at TEXT NOT NULL
);

-- candidates stores reviewed analysis results for later phases
CREATE TABLE IF NOT EXISTS candidates (
    id INTEGER PRIMARY KEY,
    job_id TEXT UNIQUE REFERENCES analysis_jobs(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    confidence REAL,
    instrument TEXT,
    direction TEXT,
    entry REAL,
    stop REAL,
    target REAL,
    expiry TEXT,
    uncertainty JSON,
    raw_output JSON NOT NULL,
    corrected_output JSON,
    source_timestamps JSON NOT NULL,
    linked_source_id TEXT,
    reviewed_at TEXT,
    reviewer_id TEXT,
    created_at TEXT NOT NULL
);