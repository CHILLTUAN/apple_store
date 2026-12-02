-- Apply to the selected Apple Store database. Existing orders keep a NULL key.
SET XACT_ABORT ON;
BEGIN TRANSACTION;
IF COL_LENGTH(N'dbo.Orders', N'checkout_key') IS NULL
    ALTER TABLE dbo.Orders ADD checkout_key CHAR(32) NULL;

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.Orders') AND name = N'UX_Orders_checkout_key')
    EXEC(N'CREATE UNIQUE INDEX UX_Orders_checkout_key ON dbo.Orders(checkout_key) WHERE checkout_key IS NOT NULL');

-- SQL Server's single-column UNIQUE constraint permits only one NULL email.
-- Install uniqueness for supplied emails before removing the older constraint.
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.Users') AND name = N'UX_Users_email_present')
    CREATE UNIQUE INDEX UX_Users_email_present ON dbo.Users(email) WHERE email IS NOT NULL;

DECLARE @old_email_constraint sysname;
SELECT @old_email_constraint = kc.name
FROM sys.key_constraints kc
JOIN sys.index_columns ic ON ic.object_id = kc.parent_object_id AND ic.index_id = kc.unique_index_id
WHERE kc.parent_object_id = OBJECT_ID(N'dbo.Users') AND kc.type = 'UQ'
  AND COL_NAME(ic.object_id, ic.column_id) = N'email'
  AND NOT EXISTS (SELECT 1 FROM sys.index_columns other WHERE other.object_id = ic.object_id
      AND other.index_id = ic.index_id AND other.key_ordinal > 1);
IF @old_email_constraint IS NOT NULL
BEGIN
    DECLARE @drop_old nvarchar(400) = N'ALTER TABLE dbo.Users DROP CONSTRAINT ' + QUOTENAME(@old_email_constraint);
    EXEC sys.sp_executesql @drop_old;
END;
COMMIT TRANSACTION;
