-- Table 6: guarantor_debts
CREATE TABLE guarantor_debts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    group_id UUID NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
    guarantor_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    defaulter_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    original_amount NUMERIC(12,2) NOT NULL,
    remaining_amount NUMERIC(12,2) NOT NULL,
    amount_recovered NUMERIC(12,2) NOT NULL DEFAULT 0,
    status VARCHAR(20) NOT NULL DEFAULT 'outstanding',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_guarantor_debts_guarantor ON guarantor_debts(guarantor_id, status);

-- Table 7: emergency_fund_requests
CREATE TABLE emergency_fund_requests (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    group_id UUID NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
    requester_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    amount NUMERIC(12,2) NOT NULL,
    category VARCHAR(100) NOT NULL,
    reason TEXT NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'pending',
    votes_required INTEGER NOT NULL,
    votes_received INTEGER NOT NULL DEFAULT 0,
    rejection_votes INTEGER NOT NULL DEFAULT 0,
    celo_tx_hash TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    resolved_at TIMESTAMPTZ
);

CREATE INDEX idx_emergency_requests_group_status ON emergency_fund_requests(group_id, status);

-- Table 8: emergency_fund_votes
CREATE TABLE emergency_fund_votes (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id UUID NOT NULL REFERENCES emergency_fund_requests(id) ON DELETE CASCADE,
    voter_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    vote VARCHAR(10) NOT NULL,
    voted_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (request_id, voter_id)
);
