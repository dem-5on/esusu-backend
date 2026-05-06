ALTER TABLE groups
ADD COLUMN IF NOT EXISTS currency VARCHAR(3) NOT NULL DEFAULT 'GHS';

ALTER TABLE groups
ADD CONSTRAINT chk_group_currency_length
CHECK (char_length(currency) = 3);
