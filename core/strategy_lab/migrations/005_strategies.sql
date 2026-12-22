-- Phase 5 strategies and historical replay migration
-- Applied automatically by the Strategy Lab Store migration mechanism

CREATE TABLE IF NOT EXISTS trading_strategies (
    id TEXT PRIMARY KEY,
    slug TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    description TEXT,
    symbol TEXT,
    timeframe TEXT,
    fidelity TEXT NOT NULL DEFAULT 'approximate',
    status TEXT NOT NULL DEFAULT 'draft',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS strategy_versions (
    id TEXT PRIMARY KEY,
    strategy_id TEXT NOT NULL REFERENCES trading_strategies(id) ON DELETE CASCADE,
    version INTEGER NOT NULL,
    indicator_version_id TEXT REFERENCES indicator_versions(id),
    rules JSON NOT NULL,
    session JSON NOT NULL,
    exits JSON NOT NULL,
    sizing JSON NOT NULL,
    costs JSON NOT NULL,
    status TEXT NOT NULL DEFAULT 'draft',
    approval_note TEXT,
    approved_at TEXT,
    approved_by TEXT,
    created_at TEXT NOT NULL,
    UNIQUE(strategy_id, version)
);

CREATE TABLE IF NOT EXISTS strategy_backtests (
    id TEXT PRIMARY KEY,
    strategy_version_id TEXT NOT NULL REFERENCES strategy_versions(id) ON DELETE CASCADE,
    split TEXT NOT NULL DEFAULT 'in_sample',
    symbol TEXT NOT NULL,
    timeframe TEXT NOT NULL,
    start_time TEXT NOT NULL,
    end_time TEXT NOT NULL,
    bar_count INTEGER NOT NULL,
    config JSON NOT NULL,
    metrics JSON NOT NULL,
    trades JSON NOT NULL,
    signals JSON NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_strategy_versions_strategy
    ON strategy_versions(strategy_id, version);
CREATE INDEX IF NOT EXISTS idx_strategy_backtests_version
    ON strategy_backtests(strategy_version_id, split, created_at);

INSERT INTO _meta (key, value) VALUES ('schema_version', '5')
    ON CONFLICT(key) DO UPDATE SET value = '5';
