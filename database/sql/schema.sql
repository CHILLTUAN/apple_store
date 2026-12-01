CREATE TABLE Users (
    user_id INT IDENTITY(1, 1) PRIMARY KEY,
    full_name NVARCHAR(100) NOT NULL,
    phone VARCHAR(15),
    email VARCHAR(100),
    address NVARCHAR(255),
    username VARCHAR(50) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    role TINYINT NOT NULL DEFAULT 3,
    is_active BIT DEFAULT 1,
    created_at DATETIME DEFAULT GETDATE()
)
GO

CREATE UNIQUE INDEX UX_Users_email_present ON Users(email) WHERE email IS NOT NULL
GO

CREATE TABLE Categories (
    category_id INT IDENTITY(1, 1) PRIMARY KEY,
    category_name NVARCHAR(100) NOT NULL,
    is_active BIT DEFAULT 1,
    created_at DATETIME DEFAULT GETDATE(),
    slug VARCHAR(100) NOT NULL UNIQUE,
    image_url NVARCHAR(255) NULL
)
GO

CREATE TABLE StoreSettings (
    setting_key NVARCHAR(100) NOT NULL PRIMARY KEY,
    setting_value INT NOT NULL
)
GO

INSERT INTO StoreSettings (setting_key, setting_value)
VALUES (N'homepage_products_per_category', 4)
GO


CREATE TABLE Products (
    product_id INT IDENTITY(1, 1) PRIMARY KEY,
    category_id INT NOT NULL,
    product_name NVARCHAR(200) NOT NULL,
    color NVARCHAR(50),
    description NVARCHAR(MAX),
    price DECIMAL(18, 2) NOT NULL CONSTRAINT CK_Products_price CHECK (price >= 0),
    stock_quantity INT NOT NULL DEFAULT 0 CONSTRAINT CK_Products_stock CHECK (stock_quantity >= 0),
    is_active BIT NOT NULL DEFAULT 1,
    created_at DATETIME NOT NULL DEFAULT GETDATE(),
    ram VARCHAR(20),
    rom VARCHAR(20),
    charger_power VARCHAR(20),

    FOREIGN KEY (category_id)
        REFERENCES Categories(category_id)
);
GO

CREATE TABLE ProductImages (
    image_id INT IDENTITY(1, 1) PRIMARY KEY,
    product_id INT NOT NULL,
    image_url VARCHAR(255) NOT NULL,
    is_primary BIT DEFAULT 0,
    created_at DATETIME DEFAULT GETDATE(),

    FOREIGN KEY (product_id)
        REFERENCES Products(product_id)
)
GO

CREATE TABLE Orders (
    order_id INT IDENTITY(1, 1) PRIMARY KEY,
    user_id INT NOT NULL,
    order_date DATETIME DEFAULT GETDATE(),
    total_amount DECIMAL(18, 2) NOT NULL,
    payment_method NVARCHAR(50),
    payment_status NVARCHAR(50) DEFAULT N'Chưa thanh toán',
    shipping_address NVARCHAR(255) NOT NULL,
    shipping_fee DECIMAL(18, 2) DEFAULT 0,
    order_status NVARCHAR(50) DEFAULT N'Chờ duyệt',
    note NVARCHAR(MAX),
    checkout_key CHAR(32) NULL,
    stock_committed BIT NOT NULL CONSTRAINT DF_Orders_stock_committed DEFAULT 1,

    FOREIGN KEY (user_id)
        REFERENCES Users(user_id)
)
GO

CREATE UNIQUE INDEX UX_Orders_checkout_key ON Orders(checkout_key) WHERE checkout_key IS NOT NULL
GO

CREATE TABLE CustomerNotifications (
    notification_id BIGINT IDENTITY(1, 1) PRIMARY KEY,
    user_id INT NOT NULL,
    order_id INT NOT NULL,
    notification_type NVARCHAR(30) NOT NULL,
    title NVARCHAR(120) NOT NULL,
    message NVARCHAR(500) NOT NULL,
    is_read BIT NOT NULL CONSTRAINT DF_CustomerNotifications_is_read DEFAULT 0,
    created_at DATETIME NOT NULL CONSTRAINT DF_CustomerNotifications_created_at DEFAULT GETDATE(),

    FOREIGN KEY (user_id)
        REFERENCES Users(user_id)
        ON DELETE CASCADE
)
GO

CREATE INDEX IX_CustomerNotifications_user_unread_created
    ON CustomerNotifications(user_id, is_read, created_at DESC)
GO

CREATE TABLE OrderDetails (
    order_id INT NOT NULL,
    product_id INT NOT NULL,
    quantity INT NOT NULL CONSTRAINT CK_OrderDetails_quantity CHECK (quantity > 0),
    unit_price DECIMAL(18, 2) NOT NULL CONSTRAINT CK_OrderDetails_price CHECK (unit_price >= 0),
    engraving_text NVARCHAR(30) NULL,

    PRIMARY KEY(order_id, product_id),

    FOREIGN KEY (order_id)
        REFERENCES Orders(order_id),

    FOREIGN KEY (product_id)
        REFERENCES Products(product_id)
)