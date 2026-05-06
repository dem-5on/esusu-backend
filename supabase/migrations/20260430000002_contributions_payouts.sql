-- Table 4: contributions
CREATE TABLE contributions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    group_id UUID NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
    member_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    round_number INTEGER NOT NULL,
    amount NUMERIC(12,2) NOT NULL,
    platform_fee NUMERIC(12,2) NOT NULL DEFAULT 0,
    momo_transaction_id TEXT,
    celo_tx_hash TEXT,
    status VARCHAR(20) NOT NULL DEFAULT 'pending',
    due_date TIMESTAMPTZ NOT NULL,
    paid_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (group_id, member_id, round_number)
);

CREATE INDEX idx_contributions_group_round ON contributions(group_id, round_number);

-- Table 5: payouts
CREATE TABLE payouts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    group_id UUID NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
    recipient_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    round_number INTEGER NOT NULL,
    gross_amount NUMERIC(12,2) NOT NULL,
    platform_fee_collected NUMERIC(12,2) NOT NULL DEFAULT 0,
    guarantor_deduction NUMERIC(12,2) NOT NULL DEFAULT 0,
    emergency_deduction NUMERIC(12,2) NOT NULL DEFAULT 0,
    net_amount NUMERIC(12,2) NOT NULL,
    celo_tx_hash TEXT,
    momo_transaction_id TEXT,
    kotani_reference TEXT,
    status VARCHAR(20) NOT NULL DEFAULT 'pending',
    released_at TIMESTAMPTZ,
    delivered_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
