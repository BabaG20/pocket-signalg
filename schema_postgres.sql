-- PocketSignalG Cloud PostgreSQL Schema (production cloud migration target)
-- Local runtime uses equivalent SQLite WAL schema inside platform_core.py.

CREATE TABLE IF NOT EXISTS symbols (
    id BIGSERIAL PRIMARY KEY,
    symbol TEXT UNIQUE NOT NULL,
    display_name TEXT NOT NULL,
    market_type TEXT NOT NULL CHECK (market_type IN ('REAL', 'OTC')),
    enabled BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS candles (
    id BIGSERIAL PRIMARY KEY,
    symbol TEXT NOT NULL,
    timeframe TEXT NOT NULL,
    open_time DOUBLE PRECISION NOT NULL,
    close_time DOUBLE PRECISION NOT NULL,
    open DOUBLE PRECISION NOT NULL,
    high DOUBLE PRECISION NOT NULL,
    low DOUBLE PRECISION NOT NULL,
    close DOUBLE PRECISION NOT NULL,
    volume DOUBLE PRECISION,
    provider TEXT NOT NULL,
    UNIQUE (symbol, timeframe, close_time)
);
CREATE INDEX IF NOT EXISTS idx_candles_symbol_time ON candles (symbol, timeframe, close_time);

CREATE TABLE IF NOT EXISTS trading_state (
    id SMALLINT PRIMARY KEY CHECK (id = 1),
    mode TEXT NOT NULL DEFAULT 'DEMO' CHECK (mode IN ('DEMO', 'LIVE')),
    auto_trading BOOLEAN NOT NULL DEFAULT FALSE,
    emergency_stopped BOOLEAN NOT NULL DEFAULT FALSE,
    demo_balance DOUBLE PRECISION NOT NULL DEFAULT 10000.0,
    demo_starting_balance DOUBLE PRECISION NOT NULL DEFAULT 10000.0,
    demo_peak_balance DOUBLE PRECISION NOT NULL DEFAULT 10000.0,
    trade_amount DOUBLE PRECISION NOT NULL DEFAULT 10.0,
    expiry_seconds INTEGER NOT NULL DEFAULT 60,
    min_confidence DOUBLE PRECISION NOT NULL DEFAULT 65.0,
    min_confirmations INTEGER NOT NULL DEFAULT 3,
    selected_timeframe TEXT NOT NULL DEFAULT 'M1',
    selected_symbol TEXT NOT NULL DEFAULT 'EURUSD',
    live_authorized BOOLEAN NOT NULL DEFAULT FALSE,
    halt_reason TEXT,
    updated_at DOUBLE PRECISION NOT NULL
);

CREATE TABLE IF NOT EXISTS risk_configs (
    id SMALLINT PRIMARY KEY CHECK (id = 1),
    config_json JSONB NOT NULL,
    updated_at DOUBLE PRECISION NOT NULL
);

CREATE TABLE IF NOT EXISTS strategy_configs (
    id BIGSERIAL PRIMARY KEY,
    name TEXT UNIQUE NOT NULL,
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    params_json JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE TABLE IF NOT EXISTS signals (
    id BIGSERIAL PRIMARY KEY,
    symbol TEXT NOT NULL,
    direction TEXT NOT NULL CHECK (direction IN ('CALL', 'PUT', 'WAIT')),
    timeframe TEXT NOT NULL,
    expiry_seconds INTEGER NOT NULL,
    entry_price DOUBLE PRECISION,
    entry_time DOUBLE PRECISION,
    confidence DOUBLE PRECISION NOT NULL,
    strategy_votes JSONB NOT NULL,
    reasons TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'ACTIVE',
    outcome TEXT,
    expiry_price DOUBLE PRECISION,
    created_at DOUBLE PRECISION NOT NULL,
    resolved_at DOUBLE PRECISION
);

CREATE TABLE IF NOT EXISTS trades (
    id BIGSERIAL PRIMARY KEY,
    idempotency_key TEXT UNIQUE,
    mode TEXT NOT NULL CHECK (mode IN ('DEMO', 'LIVE')),
    symbol TEXT NOT NULL,
    direction TEXT NOT NULL CHECK (direction IN ('CALL', 'PUT')),
    timeframe TEXT NOT NULL DEFAULT 'M1',
    amount DOUBLE PRECISION NOT NULL,
    payout_pct DOUBLE PRECISION NOT NULL,
    expiry_seconds INTEGER NOT NULL,
    entry_price DOUBLE PRECISION NOT NULL,
    exit_price DOUBLE PRECISION,
    pnl DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    status TEXT NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN', 'SETTLED', 'REJECTED', 'CANCELLED')),
    outcome TEXT CHECK (outcome IN ('WIN', 'LOSS', 'DRAW') OR outcome IS NULL),
    source TEXT NOT NULL DEFAULT 'MANUAL',
    confidence DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    ai_reason TEXT NOT NULL DEFAULT '',
    latency_ms DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    data_source TEXT NOT NULL DEFAULT 'VALIDATED_FEED',
    opened_at DOUBLE PRECISION NOT NULL,
    expires_at DOUBLE PRECISION NOT NULL,
    settled_at DOUBLE PRECISION
);
CREATE INDEX IF NOT EXISTS idx_trades_mode_time ON trades (mode, opened_at DESC);

CREATE TABLE IF NOT EXISTS backtests (
    id BIGSERIAL PRIMARY KEY,
    symbol TEXT NOT NULL,
    strategy TEXT NOT NULL,
    total INTEGER NOT NULL,
    wins INTEGER NOT NULL,
    losses INTEGER NOT NULL,
    draws INTEGER NOT NULL,
    win_rate DOUBLE PRECISION,
    max_drawdown DOUBLE PRECISION,
    created_at DOUBLE PRECISION NOT NULL,
    details_json JSONB NOT NULL
);

CREATE TABLE IF NOT EXISTS execution_logs (
    id BIGSERIAL PRIMARY KEY,
    trade_id BIGINT REFERENCES trades (id) ON DELETE SET NULL,
    level TEXT NOT NULL,
    event TEXT NOT NULL,
    detail TEXT NOT NULL,
    latency_ms DOUBLE PRECISION,
    created_at DOUBLE PRECISION NOT NULL
);

CREATE TABLE IF NOT EXISTS notifications (
    id BIGSERIAL PRIMARY KEY,
    channel TEXT NOT NULL,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'PENDING',
    created_at DOUBLE PRECISION NOT NULL,
    sent_at DOUBLE PRECISION
);

CREATE TABLE IF NOT EXISTS audit_log (
    id BIGSERIAL PRIMARY KEY,
    action TEXT NOT NULL,
    detail TEXT NOT NULL,
    created_at DOUBLE PRECISION NOT NULL
);
