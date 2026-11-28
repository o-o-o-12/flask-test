-- Add the password field without deleting or changing existing assessments.
-- Select the intended application database before running this migration.
SET @password_column_exists = (
    SELECT COUNT(*) FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'Save' AND COLUMN_NAME = 'Password'
);
SET @password_migration = IF(
    @password_column_exists = 0,
    'ALTER TABLE Save ADD COLUMN Password VARCHAR(255) NULL',
    'SELECT 1'
);
PREPARE password_migration_statement FROM @password_migration;
EXECUTE password_migration_statement;
DEALLOCATE PREPARE password_migration_statement;
