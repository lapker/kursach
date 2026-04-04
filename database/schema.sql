-- ============================================================
-- База данных: Управление клиентской базой компании по продаже керамической плитки
-- СУБД: Microsoft SQL Server
-- ============================================================

USE master;
GO

IF EXISTS (SELECT name FROM sys.databases WHERE name = N'TileCompanyDB')
BEGIN
    ALTER DATABASE TileCompanyDB SET SINGLE_USER WITH ROLLBACK IMMEDIATE;
    DROP DATABASE TileCompanyDB;
END
GO

CREATE DATABASE TileCompanyDB
    COLLATE Cyrillic_General_CI_AS;
GO

USE TileCompanyDB;
GO

-- ============================================================
-- Таблица ролей пользователей
-- ============================================================
CREATE TABLE Roles (
    RoleID   INT IDENTITY(1,1) PRIMARY KEY,
    RoleName NVARCHAR(50) NOT NULL UNIQUE  -- 'admin', 'manager'
);
GO

INSERT INTO Roles (RoleName) VALUES (N'admin'), (N'manager');
GO

-- ============================================================
-- Таблица пользователей (администраторы и менеджеры)
-- ============================================================
CREATE TABLE Users (
    UserID        INT IDENTITY(1,1) PRIMARY KEY,
    RoleID        INT NOT NULL REFERENCES Roles(RoleID),
    Login         NVARCHAR(100) NOT NULL UNIQUE,
    PasswordHash  NVARCHAR(256) NOT NULL,   -- SHA-256 hex
    FullName      NVARCHAR(200) NOT NULL,
    Email         NVARCHAR(200) NULL,
    Phone         NVARCHAR(50)  NULL,
    IsActive      BIT NOT NULL DEFAULT 1,
    CreatedAt     DATETIME2 NOT NULL DEFAULT GETDATE(),
    LastLoginAt   DATETIME2 NULL
);
GO

-- ============================================================
-- Справочник: типы клиентов
-- ============================================================
CREATE TABLE ClientTypes (
    ClientTypeID   INT IDENTITY(1,1) PRIMARY KEY,
    TypeName       NVARCHAR(100) NOT NULL UNIQUE  -- 'Физическое лицо', 'Юридическое лицо', 'ИП'
);
GO

INSERT INTO ClientTypes (TypeName)
VALUES (N'Физическое лицо'), (N'Юридическое лицо'), (N'ИП');
GO

-- ============================================================
-- Справочник: источники привлечения клиентов
-- ============================================================
CREATE TABLE LeadSources (
    LeadSourceID INT IDENTITY(1,1) PRIMARY KEY,
    SourceName   NVARCHAR(150) NOT NULL UNIQUE
);
GO

INSERT INTO LeadSources (SourceName)
VALUES
    (N'Сайт'),
    (N'Рекомендация'),
    (N'Социальные сети'),
    (N'Холодный звонок'),
    (N'Выставка'),
    (N'Другое');
GO

-- ============================================================
-- Справочник: статусы клиентов
-- ============================================================
CREATE TABLE ClientStatuses (
    StatusID   INT IDENTITY(1,1) PRIMARY KEY,
    StatusName NVARCHAR(100) NOT NULL UNIQUE
);
GO

INSERT INTO ClientStatuses (StatusName)
VALUES
    (N'Новый'),
    (N'Активный'),
    (N'Постоянный'),
    (N'Неактивный'),
    (N'Потерянный');
GO

-- ============================================================
-- Таблица клиентов
-- ============================================================
CREATE TABLE Clients (
    ClientID         INT IDENTITY(1,1) PRIMARY KEY,
    ManagerID        INT NOT NULL REFERENCES Users(UserID),
    ClientTypeID     INT NOT NULL REFERENCES ClientTypes(ClientTypeID),
    LeadSourceID     INT NOT NULL REFERENCES LeadSources(LeadSourceID),
    StatusID         INT NOT NULL REFERENCES ClientStatuses(StatusID) DEFAULT 1,
    FullName         NVARCHAR(300) NOT NULL,
    CompanyName      NVARCHAR(300) NULL,
    Phone            NVARCHAR(50)  NOT NULL,
    Email            NVARCHAR(200) NULL,
    Address          NVARCHAR(500) NULL,
    FirstContactDate DATE NOT NULL DEFAULT CAST(GETDATE() AS DATE),
    TotalPurchases   DECIMAL(18,2) NOT NULL DEFAULT 0,
    LastPurchaseDate DATE NULL,
    Notes            NVARCHAR(MAX) NULL,
    CreatedAt        DATETIME2 NOT NULL DEFAULT GETDATE(),
    UpdatedAt        DATETIME2 NOT NULL DEFAULT GETDATE()
);
GO

-- ============================================================
-- Справочник: категории товаров
-- ============================================================
CREATE TABLE ProductCategories (
    CategoryID   INT IDENTITY(1,1) PRIMARY KEY,
    CategoryName NVARCHAR(150) NOT NULL UNIQUE
);
GO

INSERT INTO ProductCategories (CategoryName)
VALUES
    (N'Напольная плитка'),
    (N'Настенная плитка'),
    (N'Мозаика'),
    (N'Керамогранит'),
    (N'Клинкер'),
    (N'Затирка и клей'),
    (N'Аксессуары');
GO

-- ============================================================
-- Таблица товаров
-- ============================================================
CREATE TABLE Products (
    ProductID    INT IDENTITY(1,1) PRIMARY KEY,
    CategoryID   INT NOT NULL REFERENCES ProductCategories(CategoryID),
    ProductName  NVARCHAR(300) NOT NULL,
    SKU          NVARCHAR(100) NULL UNIQUE,
    Unit         NVARCHAR(50)  NOT NULL DEFAULT N'м²',
    Price        DECIMAL(18,2) NOT NULL,
    IsActive     BIT NOT NULL DEFAULT 1,
    CreatedAt    DATETIME2 NOT NULL DEFAULT GETDATE()
);
GO

-- ============================================================
-- Таблица продаж (заказов)
-- ============================================================
CREATE TABLE Sales (
    SaleID      INT IDENTITY(1,1) PRIMARY KEY,
    ClientID    INT NOT NULL REFERENCES Clients(ClientID),
    ManagerID   INT NOT NULL REFERENCES Users(UserID),
    SaleDate    DATE NOT NULL DEFAULT CAST(GETDATE() AS DATE),
    TotalAmount DECIMAL(18,2) NOT NULL DEFAULT 0,
    Notes       NVARCHAR(MAX) NULL,
    CreatedAt   DATETIME2 NOT NULL DEFAULT GETDATE()
);
GO

-- ============================================================
-- Таблица позиций продажи
-- ============================================================
CREATE TABLE SaleItems (
    SaleItemID  INT IDENTITY(1,1) PRIMARY KEY,
    SaleID      INT NOT NULL REFERENCES Sales(SaleID) ON DELETE CASCADE,
    ProductID   INT NOT NULL REFERENCES Products(ProductID),
    Quantity    DECIMAL(18,4) NOT NULL,
    UnitPrice   DECIMAL(18,2) NOT NULL,
    LineTotal   AS (Quantity * UnitPrice) PERSISTED
);
GO

-- ============================================================
-- Таблица заметок по клиентам
-- ============================================================
CREATE TABLE ClientNotes (
    NoteID    INT IDENTITY(1,1) PRIMARY KEY,
    ClientID  INT NOT NULL REFERENCES Clients(ClientID) ON DELETE CASCADE,
    AuthorID  INT NOT NULL REFERENCES Users(UserID),
    NoteText  NVARCHAR(MAX) NOT NULL,
    CreatedAt DATETIME2 NOT NULL DEFAULT GETDATE()
);
GO

-- ============================================================
-- Триггер: автоматическое обновление финансовой информации клиента
-- при добавлении продажи
-- ============================================================
CREATE TRIGGER trg_Sales_AfterInsert
ON Sales
AFTER INSERT
AS
BEGIN
    SET NOCOUNT ON;
    UPDATE c
    SET
        c.TotalPurchases   = c.TotalPurchases + i.TotalAmount,
        c.LastPurchaseDate = CASE WHEN i.SaleDate > ISNULL(c.LastPurchaseDate, '1900-01-01')
                                  THEN i.SaleDate ELSE c.LastPurchaseDate END,
        c.UpdatedAt        = GETDATE(),
        c.StatusID         = CASE
                                WHEN c.TotalPurchases + i.TotalAmount >= 15000 THEN 3  -- Постоянный (от 15 000 BYN)
                                WHEN c.TotalPurchases + i.TotalAmount > 0      THEN 2  -- Активный
                                ELSE c.StatusID
                             END
    FROM Clients c
    INNER JOIN inserted i ON c.ClientID = i.ClientID;
END;
GO

-- ============================================================
-- Триггер: пересчёт TotalAmount в Sales при изменении SaleItems
-- ============================================================
CREATE TRIGGER trg_SaleItems_AfterInsertUpdate
ON SaleItems
AFTER INSERT, UPDATE, DELETE
AS
BEGIN
    SET NOCOUNT ON;
    -- Собираем все затронутые SaleID
    DECLARE @AffectedSales TABLE (SaleID INT);
    INSERT INTO @AffectedSales SELECT DISTINCT SaleID FROM inserted;
    INSERT INTO @AffectedSales SELECT DISTINCT SaleID FROM deleted;

    UPDATE s
    SET s.TotalAmount = ISNULL((
        SELECT SUM(si.Quantity * si.UnitPrice)
        FROM SaleItems si
        WHERE si.SaleID = s.SaleID
    ), 0)
    FROM Sales s
    INNER JOIN @AffectedSales a ON s.SaleID = a.SaleID;
END;
GO

-- ============================================================
-- Триггер: обновление UpdatedAt у клиента при изменении
-- ============================================================
CREATE TRIGGER trg_Clients_AfterUpdate
ON Clients
AFTER UPDATE
AS
BEGIN
    SET NOCOUNT ON;
    IF NOT UPDATE(UpdatedAt)
    BEGIN
        UPDATE c SET c.UpdatedAt = GETDATE()
        FROM Clients c INNER JOIN inserted i ON c.ClientID = i.ClientID;
    END
END;
GO

-- ============================================================
-- Хранимая процедура: авторизация пользователя
-- ============================================================
CREATE PROCEDURE sp_AuthenticateUser
    @Login       NVARCHAR(100),
    @PasswordHash NVARCHAR(256)
AS
BEGIN
    SET NOCOUNT ON;
    SELECT
        u.UserID,
        u.Login,
        u.FullName,
        u.Email,
        u.Phone,
        u.IsActive,
        r.RoleName
    FROM Users u
    INNER JOIN Roles r ON u.RoleID = r.RoleID
    WHERE u.Login = @Login
      AND u.PasswordHash = @PasswordHash
      AND u.IsActive = 1;

    -- Обновляем дату последнего входа
    UPDATE Users SET LastLoginAt = GETDATE()
    WHERE Login = @Login AND PasswordHash = @PasswordHash AND IsActive = 1;
END;
GO

-- ============================================================
-- Хранимая процедура: статистика менеджера
-- ============================================================
CREATE PROCEDURE sp_GetManagerStats
    @ManagerID INT
AS
BEGIN
    SET NOCOUNT ON;
    SELECT
        (SELECT COUNT(*) FROM Clients WHERE ManagerID = @ManagerID) AS TotalClients,
        ISNULL((
            SELECT SUM(TotalAmount)
            FROM Sales
            WHERE ManagerID = @ManagerID
              AND YEAR(SaleDate)  = YEAR(GETDATE())
              AND MONTH(SaleDate) = MONTH(GETDATE())
        ), 0) AS MonthlySales,
        (SELECT COUNT(*) FROM Sales
         WHERE ManagerID = @ManagerID
           AND YEAR(SaleDate)  = YEAR(GETDATE())
           AND MONTH(SaleDate) = MONTH(GETDATE())) AS MonthlyDeals;
END;
GO

-- ============================================================
-- Хранимая процедура: общая статистика компании (для администратора)
-- Фильтрует по ТЕКУЩЕМУ году И месяцу
-- ============================================================
CREATE PROCEDURE sp_GetCompanyStats
AS
BEGIN
    SET NOCOUNT ON;
    DECLARE @CurYear  INT = YEAR(GETDATE());
    DECLARE @CurMonth INT = MONTH(GETDATE());
    SELECT
        (SELECT COUNT(*) FROM Clients)                          AS TotalClients,
        ISNULL((SELECT SUM(TotalAmount) FROM Sales), 0)         AS TotalSales,
        (SELECT COUNT(*) FROM Sales)                            AS TotalDeals,
        ISNULL((SELECT SUM(TotalAmount) FROM Sales
                WHERE YEAR(SaleDate)  = @CurYear
                  AND MONTH(SaleDate) = @CurMonth), 0)          AS MonthlySales,
        (SELECT COUNT(*) FROM Sales
                WHERE YEAR(SaleDate)  = @CurYear
                  AND MONTH(SaleDate) = @CurMonth)              AS MonthlyDeals,
        (SELECT COUNT(*) FROM Users WHERE RoleID = (SELECT RoleID FROM Roles WHERE RoleName = 'manager') AND IsActive = 1) AS ActiveManagers,
        (SELECT COUNT(*) FROM Clients
                WHERE YEAR(CreatedAt)  = @CurYear
                  AND MONTH(CreatedAt) = @CurMonth)             AS NewClients;
END;
GO

-- ============================================================
-- Хранимая процедура: получение списка клиентов менеджера
-- ============================================================
CREATE PROCEDURE sp_GetManagerClients
    @ManagerID INT,
    @Search    NVARCHAR(200) = NULL,
    @StatusID  INT = NULL
AS
BEGIN
    SET NOCOUNT ON;
    SELECT
        c.ClientID,
        c.FullName,
        c.CompanyName,
        c.Phone,
        c.Email,
        ct.TypeName   AS ClientType,
        cs.StatusName AS Status,
        ls.SourceName AS LeadSource,
        c.FirstContactDate,
        ISNULL((SELECT SUM(s.TotalAmount) FROM Sales s WHERE s.ClientID = c.ClientID), 0) AS TotalPurchases,
        c.LastPurchaseDate,
        c.UpdatedAt
    FROM Clients c
    INNER JOIN ClientTypes    ct ON c.ClientTypeID  = ct.ClientTypeID
    INNER JOIN ClientStatuses cs ON c.StatusID      = cs.StatusID
    INNER JOIN LeadSources    ls ON c.LeadSourceID  = ls.LeadSourceID
    WHERE c.ManagerID = @ManagerID
      AND (@Search IS NULL OR c.FullName LIKE N'%' + @Search + N'%'
                           OR c.CompanyName LIKE N'%' + @Search + N'%'
                           OR c.Phone LIKE N'%' + @Search + N'%')
      AND (@StatusID IS NULL OR c.StatusID = @StatusID)
    ORDER BY c.UpdatedAt DESC;
END;
GO

-- ============================================================
-- Хранимая процедура: получение всех клиентов (для администратора)
-- ============================================================
CREATE PROCEDURE sp_GetAllClients
    @Search    NVARCHAR(200) = NULL,
    @StatusID  INT = NULL,
    @ManagerID INT = NULL
AS
BEGIN
    SET NOCOUNT ON;
    SELECT
        c.ClientID,
        c.FullName,
        c.CompanyName,
        c.Phone,
        c.Email,
        ct.TypeName   AS ClientType,
        cs.StatusName AS Status,
        ls.SourceName AS LeadSource,
        c.FirstContactDate,
        ISNULL((SELECT SUM(s.TotalAmount) FROM Sales s WHERE s.ClientID = c.ClientID), 0) AS TotalPurchases,
        c.LastPurchaseDate,
        u.FullName    AS ManagerName,
        c.ManagerID,
        c.UpdatedAt
    FROM Clients c
    INNER JOIN ClientTypes    ct ON c.ClientTypeID  = ct.ClientTypeID
    INNER JOIN ClientStatuses cs ON c.StatusID      = cs.StatusID
    INNER JOIN LeadSources    ls ON c.LeadSourceID  = ls.LeadSourceID
    INNER JOIN Users          u  ON c.ManagerID     = u.UserID
    WHERE (@Search IS NULL OR c.FullName LIKE N'%' + @Search + N'%'
                           OR c.CompanyName LIKE N'%' + @Search + N'%'
                           OR c.Phone LIKE N'%' + @Search + N'%')
      AND (@StatusID  IS NULL OR c.StatusID  = @StatusID)
      AND (@ManagerID IS NULL OR c.ManagerID = @ManagerID)
    ORDER BY c.UpdatedAt DESC;
END;
GO

-- ============================================================
-- Хранимая процедура: создание продажи
-- ============================================================
CREATE PROCEDURE sp_CreateSale
    @ClientID   INT,
    @ManagerID  INT,
    @SaleDate   DATE,
    @Notes      NVARCHAR(MAX) = NULL,
    @SaleID     INT OUTPUT
AS
BEGIN
    SET NOCOUNT ON;
    INSERT INTO Sales (ClientID, ManagerID, SaleDate, Notes)
    VALUES (@ClientID, @ManagerID, @SaleDate, @Notes);
    SET @SaleID = SCOPE_IDENTITY();
END;
GO

-- ============================================================
-- Хранимая процедура: добавление позиции в продажу
-- ============================================================
CREATE PROCEDURE sp_AddSaleItem
    @SaleID    INT,
    @ProductID INT,
    @Quantity  DECIMAL(18,4),
    @UnitPrice DECIMAL(18,2)
AS
BEGIN
    SET NOCOUNT ON;
    INSERT INTO SaleItems (SaleID, ProductID, Quantity, UnitPrice)
    VALUES (@SaleID, @ProductID, @Quantity, @UnitPrice);
END;
GO

-- ============================================================
-- Хранимая процедура: перераспределение клиента
-- ============================================================
CREATE PROCEDURE sp_ReassignClient
    @ClientID     INT,
    @NewManagerID INT
AS
BEGIN
    SET NOCOUNT ON;
    UPDATE Clients
    SET ManagerID = @NewManagerID, UpdatedAt = GETDATE()
    WHERE ClientID = @ClientID;
END;
GO

-- ============================================================
-- Хранимая процедура: блокировка/разблокировка менеджера
-- ============================================================
CREATE PROCEDURE sp_ToggleUserActive
    @UserID   INT,
    @IsActive BIT
AS
BEGIN
    SET NOCOUNT ON;
    UPDATE Users SET IsActive = @IsActive WHERE UserID = @UserID;
END;
GO

-- ============================================================
-- Индексы для ускорения запросов
-- ============================================================
CREATE INDEX IX_Clients_ManagerID   ON Clients(ManagerID);
CREATE INDEX IX_Clients_StatusID    ON Clients(StatusID);
CREATE INDEX IX_Sales_ClientID      ON Sales(ClientID);
CREATE INDEX IX_Sales_ManagerID     ON Sales(ManagerID);
CREATE INDEX IX_Sales_SaleDate      ON Sales(SaleDate);
CREATE INDEX IX_SaleItems_SaleID    ON SaleItems(SaleID);
CREATE INDEX IX_ClientNotes_ClientID ON ClientNotes(ClientID);
GO

-- ============================================================
-- Тестовые данные
-- ============================================================

-- Пароли (SHA-256):
-- admin    / admin123  -> 240be518fabd2724ddb6f04eeb1da5967448d7e831c08c8fa822809f74c720a9
-- ivanova  / manager1  -> 380f9771d2df8566ce2bd5b8ed772b0bb74fd6457fb803ab2d267c394d89c750
-- petrov   / manager2  -> 9d05b6092d975b0884c6ba7fadb283ced03da9822ebbd13cc6b6d1855a6495ec
-- sidorova / manager3  -> 42385b24804a6609a2744d414e0bf945704427b256ab79144b9ba93f278dbea7

-- Пароль admin: admin123
-- Пароль ivanova/petrov/sidorova: manager1
INSERT INTO Users (RoleID, Login, PasswordHash, FullName, Email, Phone, IsActive)
VALUES
(1, N'admin', N'240be518fabd2724ddb6f04eeb1da5967448d7e831c08c8fa822809f74c720a9',
 N'Администратор Системы', N'admin@fsngallery.by', N'+375291000000', 1),

(2, N'ivanova', N'0a041b9462caa4a31bac3567e0b6e6fd9100787db2ab433d96f6d178cabfce90',
 N'Иванова Мария Сергеевна', N'ivanova@fsngallery.by', N'+375291111111', 1),

(2, N'petrov', N'0a041b9462caa4a31bac3567e0b6e6fd9100787db2ab433d96f6d178cabfce90',
 N'Петров Алексей Владимирович', N'petrov@fsngallery.by', N'+375292222222', 1),

(2, N'sidorova', N'0a041b9462caa4a31bac3567e0b6e6fd9100787db2ab433d96f6d178cabfce90',
 N'Сидорова Елена Николаевна', N'sidorova@fsngallery.by', N'+375293333333', 1);
GO

-- Товары (цены в BYN)
INSERT INTO Products (CategoryID, ProductName, SKU, Unit, Price)
VALUES
(1, N'Плитка напольная "Мрамор Белый" 60x60', N'FL-MW-6060', N'м²', 89.90),
(1, N'Плитка напольная "Антрацит" 60x60',     N'FL-AN-6060', N'м²', 62.50),
(1, N'Плитка напольная "Дерево Дуб" 20x120',  N'FL-WO-20120',N'м²', 105.00),
(2, N'Плитка настенная "Белая глянец" 30x60', N'WL-WG-3060', N'м²', 38.50),
(2, N'Плитка настенная "Серый камень" 30x60', N'WL-GS-3060', N'м²', 52.00),
(3, N'Мозаика стеклянная "Аква" 30x30',       N'MO-AQ-3030', N'м²', 145.00),
(4, N'Керамогранит "Индастриал" 60x60',       N'PG-IN-6060', N'м²', 71.00),
(4, N'Керамогранит "Лофт Серый" 80x80',       N'PG-LG-8080', N'м²', 122.00),
(5, N'Клинкер "Терракота" 30x30',             N'CL-TE-3030', N'м²', 58.00),
(6, N'Затирка Ceresit CE 33 (2кг)',            N'GR-CE-2KG',  N'шт', 14.50),
(6, N'Клей плиточный Knauf Flex (25кг)',       N'GL-KN-25KG', N'шт', 22.00),
(7, N'Крестики для плитки 2мм (100шт)',        N'AC-CR-2MM',  N'уп', 2.80);
GO

-- Клиенты (белорусские номера и адреса, суммы в BYN)
INSERT INTO Clients (ManagerID, ClientTypeID, LeadSourceID, StatusID, FullName, CompanyName, Phone, Email, Address, FirstContactDate, TotalPurchases, LastPurchaseDate, Notes)
VALUES
(2, 2, 1, 3, N'ООО "СтройМастер"',         N'ООО "СтройМастер"',         N'+375291501020', N'info@stroymaster.by',   N'г. Минск, ул. Строителей, 15', '2024-01-10', 27500.00, '2025-02-15', N'Крупный застройщик, постоянный клиент'),
(2, 1, 2, 2, N'Козлов Дмитрий Иванович',   NULL,                          N'+375291234567', N'kozlov@mail.ru',        N'г. Минск, ул. Ленина, 5, кв. 12', '2024-03-15', 4100.00,  '2025-01-20', N'Ремонт квартиры'),
(2, 3, 3, 2, N'ИП Смирнова Анна',          N'ИП Смирнова А.В.',          N'+375339876543', N'smirnova@gmail.com',    N'г. Минск, пр. Независимости, 88', '2024-05-20', 10500.00, '2025-03-01', N'Дизайнер интерьеров'),
(3, 2, 1, 3, N'ОАО "ТехноСтрой"',          N'ОАО "ТехноСтрой"',          N'+375176002030', N'info@technostroy.by',   N'г. Минск, ул. Промышленная, 3', '2023-11-05', 41000.00, '2025-03-10', N'Генеральный подрядчик'),
(3, 1, 4, 1, N'Новиков Сергей Петрович',   NULL,                          N'+375295554433', N'novikov@tut.by',        N'г. Минск, ул. Садовая, 22, кв. 5', '2025-03-18', 0.00,     NULL,         N'Первичный контакт, интересует напольная плитка'),
(3, 2, 5, 2, N'ООО "ДизайнПроект"',        N'ООО "ДизайнПроект"',        N'+375177003040', N'design@designproject.by',N'г. Минск, пр. Победителей, 10', '2024-07-12', 15800.00, '2025-02-28', N'Дизайн-студия'),
(4, 1, 2, 2, N'Фёдорова Ольга Михайловна', NULL,                          N'+375292223344', N'fedorova@mail.ru',      N'г. Гродно, ул. Победы, 7, кв. 34', '2024-09-01', 3100.00,  '2024-12-15', N'Ремонт ванной комнаты'),
(4, 2, 1, 3, N'ОАО "МегаСтрой"',           N'ОАО "МегаСтрой"',           N'+375178004050', N'info@megastroy.by',     N'г. Минск, ул. Заводская, 1', '2023-06-15', 68000.00, '2025-03-05', N'Крупнейший клиент компании');
GO

-- Продажи
INSERT INTO Sales (ClientID, ManagerID, SaleDate, Notes)
VALUES
(1, 2, '2025-02-15', N'Поставка для ЖК "Северный"'),
(2, 2, '2025-01-20', N'Ремонт квартиры, кухня и коридор'),
(3, 2, '2025-03-01', N'Заказ для клиента дизайнера'),
(4, 3, '2025-03-10', N'Поставка для офисного центра'),
(6, 3, '2025-02-28', N'Заказ для дизайн-проекта'),
(7, 4, '2024-12-15', N'Ванная комната'),
(8, 4, '2025-03-05', N'Поставка для торгового центра');
GO

-- Позиции продаж (цены в BYN)
INSERT INTO SaleItems (SaleID, ProductID, Quantity, UnitPrice)
VALUES
(1, 1, 200, 89.90),
(1, 10, 50, 14.50),
(1, 11, 100, 22.00),
(2, 4, 45, 38.50),
(2, 10, 10, 14.50),
(3, 6, 30, 145.00),
(3, 5, 40, 52.00),
(4, 7, 350, 71.00),
(4, 11, 200, 22.00),
(5, 8, 80, 122.00),
(5, 1, 50, 89.90),
(6, 4, 25, 38.50),
(6, 10, 5, 14.50),
(7, 7, 500, 71.00),
(7, 8, 200, 122.00);
GO

-- Заметки
INSERT INTO ClientNotes (ClientID, AuthorID, NoteText)
VALUES
(1, 2, N'Обсудили новый проект ЖК "Западный". Ожидаем заявку на 500 м² керамогранита.'),
(1, 2, N'Клиент запросил каталог новинок 2026 года. Отправлен по email.'),
(2, 2, N'Клиент доволен качеством плитки. Рекомендует нас знакомым.'),
(4, 3, N'Переговоры о долгосрочном контракте на поставку. Встреча назначена на следующую неделю.'),
(6, 3, N'Дизайнер работает над проектом загородного дома. Интересует мозаика и керамогранит.'),
(8, 4, N'Обсуждаем поставку для нового торгового центра в Подмосковье. Объём ~2000 м².'),
(8, 4, N'Клиент запросил скидку 5% при объёме от 1000 м². Согласовано с руководством.');
GO

PRINT N'База данных TileCompanyDB успешно создана и заполнена тестовыми данными.';
GO
