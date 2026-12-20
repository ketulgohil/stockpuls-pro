-- Phase 3 creator migration
-- Applied automatically by the Strategy Lab Store migration mechanism

-- creator_profiles tracks creator profiles and monitoring state
CREATE TABLE IF NOT EXISTS creator_profiles (
    username TEXT PRIMARY KEY,
    status TEXT NOT NULL DEFAULT 'active',
    last_checked TEXT,
    check_interval INTEGER NOT NULL DEFAULT 86400,
    failed_streak INTEGER NOT NULL DEFAULT 0,
    restricted_media BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- check_history tracks individual monitoring check attempts
CREATE TABLE IF NOT EXISTS check_history (
    id INTEGER PRIMARY KEY,
    profile_username TEXT NOT NULL REFERENCES creator_profiles(username) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    status TEXT NOT NULL,
    error TEXT,
    evidence_summary TEXT,
    media_id TEXT,
    captured_at TEXT,
    raw_response_metadata JSON,
    created_at TEXT NOT NULL
);

-- Deduplicate posts by platform media ID
CREATE UNIQUE INDEX IF NOT EXISTS idx_check_history_media
    ON check_history(profile_username, media_id)
    WHERE media_id IS NOT NULL;

-- Index for fast profile lookups
CREATE INDEX IF NOT EXISTS idx_check_history_profile ON check_history(profile_username);
CREATE INDEX IF NOT EXISTS idx_check_history_status ON check_history(status);

-- Schema version marker
CREATE TABLE IF NOT EXISTS _meta (
    key TEXT PRIMARY KEY,
    value TEXT
);
INSERT INTO _meta (key, value) VALUES ('schema_version', '3') ON CONFLICT(key) DO UPDATE SET value = '3';