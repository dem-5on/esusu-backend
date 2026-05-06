-- Migration: per-member invite tokens for the 3-level invite tree
-- The groups.invite_token is the admin's root invite link (level 1 invites).
-- Each member can generate their own unique invite link stored in this table.

CREATE TABLE group_invites (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    group_id UUID NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
    inviter_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,

    -- The level the NEW member would receive (inviter_level + 1; admin link is level 1)
    invite_level SMALLINT NOT NULL,

    -- Unique shareable token
    token VARCHAR(80) UNIQUE NOT NULL,

    -- Status lifecycle
    status VARCHAR(20) NOT NULL DEFAULT 'pending',  -- pending | accepted | declined | expired

    -- Who accepted (set on accept)
    accepted_by UUID REFERENCES users(id) ON DELETE SET NULL,

    -- Admin must approve level 2 and 3 accepts before the member is fully active
    requires_admin_approval BOOLEAN NOT NULL DEFAULT false,
    admin_approved BOOLEAN,  -- NULL = not yet reviewed; true = approved; false = rejected

    -- Expiry (NULL = never expires)
    expires_at TIMESTAMPTZ,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT chk_invite_level CHECK (invite_level BETWEEN 1 AND 3),
    CONSTRAINT chk_status CHECK (status IN ('pending', 'accepted', 'declined', 'expired'))
);

CREATE INDEX idx_group_invites_token ON group_invites(token);
CREATE INDEX idx_group_invites_group_id ON group_invites(group_id);
CREATE INDEX idx_group_invites_inviter ON group_invites(inviter_id);

-- Group members may have a status of 'pending_approval' before admin approves level 2/3 joins
ALTER TABLE group_members
    DROP CONSTRAINT IF EXISTS chk_status,
    ADD CONSTRAINT chk_status CHECK (
        status IN ('pending_approval', 'active', 'defaulted', 'removed', 'completed')
    );
