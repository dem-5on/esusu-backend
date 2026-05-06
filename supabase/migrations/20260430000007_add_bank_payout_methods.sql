-- Add bank payout method fields and payout method type
ALTER TABLE users ADD COLUMN IF NOT EXISTS payout_method_type VARCHAR(10) DEFAULT 'momo';
ALTER TABLE users ADD COLUMN IF NOT EXISTS bank_id VARCHAR(20);
ALTER TABLE users ADD COLUMN IF NOT EXISTS bank_account_name VARCHAR(100);
ALTER TABLE users ADD COLUMN IF NOT EXISTS bank_account_number VARCHAR(30);
