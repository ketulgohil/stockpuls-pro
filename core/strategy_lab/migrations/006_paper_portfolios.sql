-- Phase 6 isolated paper portfolios migration
-- Applied automatically by the Strategy Lab Store migration mechanism

CREATE TABLE IF NOT EXISTS paper_accounts (
    id TEXT PRIMARY KEY,
    slug TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'strategy',
    currency TEXT NOT NULL DEFAULT 'INR',
    initial_capital REAL NOT NULL,
    cash REAL NOT NULL,
    paused BOOLEAN NOT NULL DEFAULT 0,
    execution_enabled BOOLEAN NOT NULL DEFAULT 0,
    risk_limits JSON NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- Positions scoped strictly by (account_id, symbol) for full account isolation
CREATE TABLE IF NOT EXISTS paper_positions (
    account_id TEXT NOT NULL REFERENCES paper_accounts(id) ON DELETE CASCADE,
    symbol TEXT NOT NULL,
    direction TEXT NOT NULL DEFAULT 'bullish',
    qty REAL NOT NULL,
    avg_price REAL NOT NULL,
    cost_basis REAL NOT NULL,
    stop_price REAL,
    target_price REAL,
    source_ref TEXT,
    strategy_version_id TEXT REFERENCES strategy_versions(id),
    opened_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (account_id, symbol)
);

-- Orders deduplicated per account by execution_key
CREATE TABLE IF NOT EXISTS paper_orders (
    id TEXT PRIMARY KEY,
    account_id TEXT NOT NULL REFERENCES paper_accounts(id) ON DELETE CASCADE,
    execution_key TEXT NOT NULL,
    symbol TEXT NOT NULL,
    side TEXT NOT NULL,
    qty REAL NOT NULL,
    price REAL NOT NULL,
    fees REAL NOT NULL DEFAULT 0,
    slippage REAL NOT NULL DEFAULT 0,
    realized_pnl REAL NOT NULL DEFAULT 0,
    status TEXT NOT NULL,
    reject_reason TEXT,
    source_kind TEXT NOT NULL,
    source_ref TEXT,
    strategy_version_id TEXT REFERENCES strategy_versions(id),
    signal_time TEXT,
    quote_time TEXT,
    created_at TEXT NOT NULL,
    UNIQUE(account_id, execution_key)
);

-- Direct stock calls with immutable creation history and linked amendments
CREATE TABLE IF NOT EXISTS stock_calls (
    id TEXT PRIMARY KEY,
    source_id TEXT,
    creator TEXT,
    symbol TEXT NOT NULL,
    direction TEXT NOT NULL,
    entry_price REAL,
    stop_price REAL,
    target_price REAL,
    status TEXT NOT NULL DEFAULT 'active',
    published_at TEXT NOT NULL,
    discovered_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS stock_call_updates (
    id TEXT PRIMARY KEY,
    call_id TEXT NOT NULL REFERENCES stock_calls(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    payload JSON NOT NULL,
    note TEXT,
    event_time TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_paper_orders_account
    ON paper_orders(account_id, created_at);
CREATE INDEX IF NOT EXISTS idx_stock_call_updates_call
    ON stock_call_updates(call_id, event_time);

INSERT INTO _meta (key, value) VALUES ('schema_version', '6')
    ON CONFLICT(key) DO UPDATE SET value = '6';
