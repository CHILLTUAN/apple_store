-- Run after schema.sql and seed.sql in a freshly created demo catalog.
IF DB_NAME() NOT LIKE N'AppleStore[_]Demo[_]%'
    THROW 51000, 'Expected a dedicated AppleStore_Demo_ database.', 1;
SET XACT_ABORT ON;
BEGIN TRANSACTION;
IF EXISTS (SELECT 1 FROM dbo.Orders WITH (HOLDLOCK))
    THROW 51001, 'Demo inventory can only be initialized before the first order.', 1;
UPDATE dbo.Products
SET stock_quantity = 5
WHERE product_id IN (2, 6, 8) AND product_name = N'MacBook Air 13 inch M5 32GB' AND is_active = 1;
IF @@ROWCOUNT <> 3
    THROW 51002, 'Expected three original seeded variants.', 1;
COMMIT TRANSACTION;
