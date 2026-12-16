-- depends: 481
-- This optional analytics table predates the versioned schema. Never mark
-- historical or older-writer rows as production. NULL means unknown.
SET LOCAL lock_timeout = '5s';
ALTER TABLE IF EXISTS workflow_analytics
    ADD COLUMN IF NOT EXISTS served_in_production boolean;

-- === ROLLBACK ===
-- Older application versions can read around the extra nullable column.
SET LOCAL lock_timeout = '5s';
DO $$
BEGIN
    IF EXISTS (SELECT FROM pg_attribute
               WHERE attrelid = to_regclass('workflow_analytics')
                 AND attname = 'served_in_production' AND NOT attisdropped) THEN
        LOCK TABLE workflow_analytics IN ACCESS EXCLUSIVE MODE;
        IF EXISTS (SELECT FROM workflow_analytics WHERE served_in_production IS NOT NULL) THEN
            RAISE EXCEPTION 'Preserve recorded workflow origins';
        END IF;
        ALTER TABLE workflow_analytics DROP COLUMN served_in_production;
    END IF;
END $$;
