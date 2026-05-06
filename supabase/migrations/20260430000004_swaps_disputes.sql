-- Table 9: position_swaps
CREATE TABLE position_swaps (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    group_id UUID NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
    requester_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    target_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    requester_position INTEGER NOT NULL,
    target_position INTEGER NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'pending',
    requested_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    resolved_at TIMESTAMPTZ
);

-- Table 10: disputes
CREATE TABLE disputes (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    group_id UUID NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
    raised_by UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    against_user UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    dispute_type VARCHAR(30) NOT NULL,
    description TEXT NOT NULL,
    evidence_path TEXT,
    status VARCHAR(20) NOT NULL DEFAULT 'open',
    resolution TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    resolved_at TIMESTAMPTZ
);
