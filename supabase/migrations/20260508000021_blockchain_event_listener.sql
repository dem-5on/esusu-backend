CREATE TABLE IF NOT EXISTS blockchain_event_cursors (
    listener_name TEXT PRIMARY KEY,
    last_processed_block BIGINT NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS blockchain_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    contract_address VARCHAR(42) NOT NULL,
    event_name TEXT NOT NULL,
    tx_hash TEXT NOT NULL,
    log_index INTEGER NOT NULL,
    block_number BIGINT NOT NULL,
    payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    processed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (tx_hash, log_index)
);

CREATE INDEX IF NOT EXISTS idx_blockchain_events_contract_block
ON blockchain_events(contract_address, block_number);

CREATE INDEX IF NOT EXISTS idx_blockchain_events_event_name
ON blockchain_events(event_name);

CREATE UNIQUE INDEX IF NOT EXISTS idx_payouts_group_round_unique
ON payouts(group_id, round_number);
