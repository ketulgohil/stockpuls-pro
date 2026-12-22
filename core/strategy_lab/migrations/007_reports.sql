-- Phase 7 daily reports and activity log migration
-- Applied automatically by the Strategy Lab Store migration mechanism

CREATE TABLE IF NOT EXISTS strategy_reports (
    id TEXT PRIMARY KEY,
    report_date TEXT NOT NULL,
    market_close_utc TEXT NOT NULL DEFAULT '15:30',
    delivery_key TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL DEFAULT 'generated',
    payload JSON NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS strategy_activity_log (
    id TEXT PRIMARY KEY,
    category TEXT NOT NULL,
    severity TEXT NOT NULL DEFAULT 'info',
    message TEXT NOT NULL,
    metadata JSON NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_strategy_reports_date
    ON strategy_reports(report_date, created_at);
CREATE INDEX IF NOT EXISTS idx_strategy_activity_log_created
    ON strategy_activity_log(created_at);

INSERT INTO _meta (key, value) VALUES ('schema_version', '7')
    ON CONFLICT(key) DO UPDATE SET value = '7';
