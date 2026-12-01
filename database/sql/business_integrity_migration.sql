-- Apply to an approved database. Invalid existing rows fail validation atomically.
SET XACT_ABORT ON;
BEGIN TRANSACTION;
IF OBJECT_ID(N'dbo.CK_Products_price', N'C') IS NULL
    ALTER TABLE dbo.Products WITH CHECK ADD CONSTRAINT CK_Products_price CHECK (price >= 0);
IF OBJECT_ID(N'dbo.CK_Products_stock', N'C') IS NULL
    ALTER TABLE dbo.Products WITH CHECK ADD CONSTRAINT CK_Products_stock CHECK (stock_quantity >= 0);
IF OBJECT_ID(N'dbo.CK_OrderDetails_quantity', N'C') IS NULL
    ALTER TABLE dbo.OrderDetails WITH CHECK ADD CONSTRAINT CK_OrderDetails_quantity CHECK (quantity > 0);
IF OBJECT_ID(N'dbo.CK_OrderDetails_price', N'C') IS NULL
    ALTER TABLE dbo.OrderDetails WITH CHECK ADD CONSTRAINT CK_OrderDetails_price CHECK (unit_price >= 0);
COMMIT TRANSACTION;
