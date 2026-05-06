-- Table 1: users
CREATE TABLE users (
    id UUID PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
    phone_number VARCHAR(20) UNIQUE NOT NULL,
    full_name VARCHAR(100) NOT NULL,
    password_hash TEXT NOT NULL,
    transaction_pin_hash TEXT,
    kyc_status VARCHAR(20) NOT NULL DEFAULT 'pending',
    ghana_card_number TEXT,
    kyc_document_path TEXT,
    selfie_path TEXT,
    kyc_reference TEXT,
    momo_number VARCHAR(20),
    momo_provider VARCHAR(20),
    celo_wallet_address VARCHAR(42),
    trust_score INTEGER NOT NULL DEFAULT 50,
    is_active BOOLEAN NOT NULL DEFAULT true,
    otp_code VARCHAR(10),
    otp_expires_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_trust_score CHECK (trust_score BETWEEN 0 AND 100)
);




-- Table 2: groups
CREATE TABLE groups (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name VARCHAR(60) NOT NULL,
    description TEXT,
    photo_path TEXT,
    admin_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    contribution_amount NUMERIC(12,2) NOT NULL,
    frequency VARCHAR(20) NOT NULL,
    max_members INTEGER NOT NULL,
    max_invite_depth INTEGER NOT NULL DEFAULT 3,
    emergency_fund_seed NUMERIC(12,2) NOT NULL DEFAULT 0,
    emergency_fund_balance NUMERIC(12,2) NOT NULL DEFAULT 0,
    emergency_fund_categories TEXT[],
    emergency_approval_threshold NUMERIC(4,2) NOT NULL DEFAULT 0.67,
    status VARCHAR(20) NOT NULL DEFAULT 'forming',
    current_round INTEGER NOT NULL DEFAULT 0,
    payout_order_type VARCHAR(20) NOT NULL DEFAULT 'join_order',
    smart_contract_address VARCHAR(42),
    invite_token VARCHAR(64) UNIQUE NOT NULL,
    invite_expires_at TIMESTAMPTZ,
    cycle_start_date TIMESTAMPTZ,
    cycle_end_date TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_contribution_amount CHECK (contribution_amount > 0),
    CONSTRAINT chk_emergency_threshold CHECK (emergency_approval_threshold BETWEEN 0.5 AND 1.0)
);

-- Table 3: group_members
CREATE TABLE group_members (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    group_id UUID NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    invited_by UUID REFERENCES users(id) ON DELETE SET NULL,
    invite_level SMALLINT NOT NULL,
    payout_position INTEGER NOT NULL,
    join_date TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    guarantor_debt NUMERIC(12,2) NOT NULL DEFAULT 0,
    emergency_advance NUMERIC(12,2) NOT NULL DEFAULT 0,
    status VARCHAR(20) NOT NULL DEFAULT 'active',
    has_received_payout BOOLEAN NOT NULL DEFAULT false,
    payout_received_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (group_id, user_id),
    UNIQUE (group_id, payout_position),
    CONSTRAINT chk_invite_level CHECK (invite_level BETWEEN 1 AND 3),
    CONSTRAINT chk_payout_position CHECK (payout_position > 0),
    CONSTRAINT chk_guarantor_debt CHECK (guarantor_debt >= 0),
    CONSTRAINT chk_emergency_advance CHECK (emergency_advance >= 0)
);

CREATE INDEX idx_group_members_group_id ON group_members(group_id);
