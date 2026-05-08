ALTER TABLE emergency_fund_requests
ADD COLUMN IF NOT EXISTS on_chain_request_id BIGINT;

CREATE UNIQUE INDEX IF NOT EXISTS idx_emergency_requests_group_on_chain_request
ON emergency_fund_requests(group_id, on_chain_request_id)
WHERE on_chain_request_id IS NOT NULL;
