"""
Flask backend для системы управления клиентской базой
компании FSN GALLERY.
Flask также раздаёт статические файлы frontend.
"""

from flask import Flask, request, jsonify, session, send_from_directory, redirect
from flask_cors import CORS
import pyodbc
import hashlib
import os
from datetime import datetime, date
from functools import wraps

# Путь к папке frontend (рядом с backend/)
BASE_DIR     = os.path.dirname(os.path.abspath(__file__))
FRONTEND_DIR = os.path.join(BASE_DIR, '..', 'frontend')

app = Flask(__name__, static_folder=FRONTEND_DIR, static_url_path='')
app.secret_key = os.environ.get('SECRET_KEY', 'fsn-gallery-secret-key-2026')

# CORS не нужен когда frontend и backend на одном origin,
# но оставим для совместимости
CORS(app, supports_credentials=True)

# ─── Конфигурация подключения к SQL Server ───────────────────────────────────
DB_CONFIG = {
    'server':   os.environ.get('DB_SERVER',   'localhost'),
    'database': os.environ.get('DB_NAME',     'TileCompanyDB'),
    'username': os.environ.get('DB_USER',     ''),
    'password': os.environ.get('DB_PASSWORD', ''),
    'trusted':  os.environ.get('DB_TRUSTED',  'yes'),   # Windows Auth по умолчанию
}


def get_connection():
    if DB_CONFIG['trusted'].lower() == 'yes':
        conn_str = (
            f"DRIVER={{ODBC Driver 17 for SQL Server}};"
            f"SERVER={DB_CONFIG['server']};"
            f"DATABASE={DB_CONFIG['database']};"
            f"Trusted_Connection=yes;"
        )
    else:
        conn_str = (
            f"DRIVER={{ODBC Driver 17 for SQL Server}};"
            f"SERVER={DB_CONFIG['server']};"
            f"DATABASE={DB_CONFIG['database']};"
            f"UID={DB_CONFIG['username']};"
            f"PWD={DB_CONFIG['password']};"
        )
    return pyodbc.connect(conn_str)


def hash_password(password: str) -> str:
    return hashlib.sha256(password.encode('utf-8')).hexdigest()


def row_to_dict(cursor, row):
    """Конвертирует строку pyodbc в словарь."""
    columns = [col[0] for col in cursor.description]
    result = {}
    for col, val in zip(columns, row):
        if isinstance(val, (datetime, date)):
            result[col] = val.isoformat()
        elif isinstance(val, bytes):
            result[col] = val.decode('utf-8')
        else:
            result[col] = val
    return result


def rows_to_list(cursor, rows):
    return [row_to_dict(cursor, r) for r in rows]


# ─── Раздача frontend ─────────────────────────────────────────────────────────

@app.route('/')
def index():
    """Корень → страница логина."""
    return send_from_directory(FRONTEND_DIR, 'login.html')


@app.route('/<path:filename>')
def static_files(filename):
    """Раздаём любые файлы из папки frontend."""
    return send_from_directory(FRONTEND_DIR, filename)


# ─── Декораторы авторизации ───────────────────────────────────────────────────

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            return jsonify({'error': 'Необходима авторизация'}), 401
        return f(*args, **kwargs)
    return decorated


def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            return jsonify({'error': 'Необходима авторизация'}), 401
        if session.get('role') != 'admin':
            return jsonify({'error': 'Недостаточно прав'}), 403
        return f(*args, **kwargs)
    return decorated


def manager_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            return jsonify({'error': 'Необходима авторизация'}), 401
        if session.get('role') not in ('manager', 'admin'):
            return jsonify({'error': 'Недостаточно прав'}), 403
        return f(*args, **kwargs)
    return decorated


# ═══════════════════════════════════════════════════════════════════════════════
# AUTH
# ═══════════════════════════════════════════════════════════════════════════════

@app.route('/api/auth/login', methods=['POST'])
def login():
    data = request.get_json()
    if not data or not data.get('login') or not data.get('password'):
        return jsonify({'error': 'Введите логин и пароль'}), 400

    pwd_hash = hash_password(data['password'])
    try:
        conn = get_connection()
        cur = conn.cursor()
        cur.execute("EXEC sp_AuthenticateUser @Login=?, @PasswordHash=?",
                    data['login'], pwd_hash)
        row = cur.fetchone()
        conn.close()
    except Exception as e:
        return jsonify({'error': f'Ошибка подключения к БД: {str(e)}'}), 500

    if not row:
        # Проверяем — может пользователь заблокирован?
        try:
            conn2 = get_connection()
            cur2 = conn2.cursor()
            cur2.execute(
                "SELECT IsActive FROM Users WHERE Login=? AND PasswordHash=?",
                data['login'], pwd_hash
            )
            row2 = cur2.fetchone()
            conn2.close()
            if row2 and row2[0] == 0:
                return jsonify({'error': 'Ваш аккаунт заблокирован. Обратитесь к администратору.', 'blocked': True}), 403
        except Exception:
            pass
        return jsonify({'error': 'Неверный логин или пароль'}), 401

    user = row_to_dict(cur, row)
    session['user_id']  = user['UserID']
    session['login']    = user['Login']
    session['fullname'] = user['FullName']
    session['role']     = user['RoleName']

    # Обновляем LastLoginAt отдельным запросом
    try:
        conn_ll = get_connection()
        cur_ll  = conn_ll.cursor()
        cur_ll.execute(
            "UPDATE Users SET LastLoginAt = GETDATE() WHERE UserID = ?",
            user['UserID']
        )
        conn_ll.commit()
        conn_ll.close()
    except Exception:
        pass  # не критично

    return jsonify({
        'user_id':  user['UserID'],
        'login':    user['Login'],
        'fullname': user['FullName'],
        'role':     user['RoleName'],
        'email':    user['Email'],
        'phone':    user['Phone'],
    })


@app.route('/api/auth/logout', methods=['POST'])
def logout():
    session.clear()
    return jsonify({'message': 'Выход выполнен'})


@app.route('/api/auth/me', methods=['GET'])
@login_required
def me():
    return jsonify({
        'user_id':  session['user_id'],
        'login':    session['login'],
        'fullname': session['fullname'],
        'role':     session['role'],
    })


# ═══════════════════════════════════════════════════════════════════════════════
# DASHBOARD / STATS
# ═══════════════════════════════════════════════════════════════════════════════

@app.route('/api/stats/manager', methods=['GET'])
@manager_required
def manager_stats():
    manager_id = session['user_id']
    try:
        conn = get_connection()
        cur = conn.cursor()
        cur.execute("EXEC sp_GetManagerStats @ManagerID=?", manager_id)
        row = cur.fetchone()
        conn.close()
        return jsonify(row_to_dict(cur, row))
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/stats/company', methods=['GET'])
@admin_required
def company_stats():
    now = datetime.now()
    cur_year  = now.year
    cur_month = now.month
    try:
        conn = get_connection()
        cur = conn.cursor()
        cur.execute("""
            SELECT
                (SELECT COUNT(*) FROM Clients) AS TotalClients,
                ISNULL((SELECT SUM(TotalAmount) FROM Sales), 0) AS TotalSales,
                (SELECT COUNT(*) FROM Sales) AS TotalDeals,
                ISNULL((
                    SELECT SUM(TotalAmount) FROM Sales
                    WHERE YEAR(SaleDate) = ? AND MONTH(SaleDate) = ?
                ), 0) AS MonthlySales,
                (SELECT COUNT(*) FROM Sales
                 WHERE YEAR(SaleDate) = ? AND MONTH(SaleDate) = ?) AS MonthlyDeals,
                (SELECT COUNT(*) FROM Users
                 WHERE RoleID = (SELECT RoleID FROM Roles WHERE RoleName = 'manager')
                   AND IsActive = 1) AS ActiveManagers,
                (SELECT COUNT(*) FROM Clients
                 WHERE YEAR(CreatedAt) = ? AND MONTH(CreatedAt) = ?) AS NewClients
        """, cur_year, cur_month, cur_year, cur_month, cur_year, cur_month)
        row = cur.fetchone()
        result = row_to_dict(cur, row)
        result['CurrentYear']  = cur_year
        result['CurrentMonth'] = cur_month
        conn.close()
        return jsonify(result)
    except Exception as e:
        return jsonify({'error': str(e)}), 500


# ═══════════════════════════════════════════════════════════════════════════════
# CLIENTS
# ═══════════════════════════════════════════════════════════════════════════════

@app.route('/api/clients', methods=['GET'])
@login_required
def get_clients():
    search    = request.args.get('search')
    status_id = request.args.get('status_id')
    manager_id_filter = request.args.get('manager_id')

    try:
        conn = get_connection()
        cur = conn.cursor()

        if session['role'] == 'admin':
            cur.execute(
                "EXEC sp_GetAllClients @Search=?, @StatusID=?, @ManagerID=?",
                search, status_id, manager_id_filter
            )
        else:
            cur.execute(
                "EXEC sp_GetManagerClients @ManagerID=?, @Search=?, @StatusID=?",
                session['user_id'], search, status_id
            )

        rows = cur.fetchall()
        conn.close()
        return jsonify(rows_to_list(cur, rows))
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/clients/<int:client_id>', methods=['GET'])
@login_required
def get_client(client_id):
    try:
        conn = get_connection()
        cur = conn.cursor()
        cur.execute("""
            SELECT
                c.ClientID, c.FullName, c.CompanyName, c.Phone, c.Email, c.Address,
                c.FirstContactDate, c.TotalPurchases, c.LastPurchaseDate, c.Notes,
                c.ManagerID,
                ct.TypeName   AS ClientType,  ct.ClientTypeID,
                cs.StatusName AS Status,       cs.StatusID,
                ls.SourceName AS LeadSource,   ls.LeadSourceID,
                u.FullName    AS ManagerName,
                c.CreatedAt,  c.UpdatedAt
            FROM Clients c
            INNER JOIN ClientTypes    ct ON c.ClientTypeID = ct.ClientTypeID
            INNER JOIN ClientStatuses cs ON c.StatusID     = cs.StatusID
            INNER JOIN LeadSources    ls ON c.LeadSourceID = ls.LeadSourceID
            INNER JOIN Users          u  ON c.ManagerID    = u.UserID
            WHERE c.ClientID = ?
        """, client_id)
        row = cur.fetchone()
        if not row:
            conn.close()
            return jsonify({'error': 'Клиент не найден'}), 404

        client = row_to_dict(cur, row)
        if session['role'] == 'manager' and client['ManagerID'] != session['user_id']:
            conn.close()
            return jsonify({'error': 'Нет доступа к этому клиенту'}), 403

        # Заметки
        cur.execute("""
            SELECT cn.NoteID, cn.NoteText, cn.CreatedAt, u.FullName AS AuthorName
            FROM ClientNotes cn
            INNER JOIN Users u ON cn.AuthorID = u.UserID
            WHERE cn.ClientID = ?
            ORDER BY cn.CreatedAt DESC
        """, client_id)
        notes = rows_to_list(cur, cur.fetchall())

        # Продажи
        cur.execute("""
            SELECT s.SaleID, s.SaleDate, s.TotalAmount, s.Notes AS SaleNotes,
                   u.FullName AS ManagerName
            FROM Sales s
            INNER JOIN Users u ON s.ManagerID = u.UserID
            WHERE s.ClientID = ?
            ORDER BY s.SaleDate DESC
        """, client_id)
        sales = rows_to_list(cur, cur.fetchall())

        # Пересчитываем TotalPurchases из реальных продаж (актуальное значение)
        actual_total = sum(float(s.get('TotalAmount') or 0) for s in sales)
        client['TotalPurchases'] = actual_total

        conn.close()
        client['notes'] = notes
        client['sales'] = sales
        return jsonify(client)
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/clients', methods=['POST'])
@manager_required
def create_client():
    data = request.get_json()
    required = ['full_name', 'phone', 'client_type_id', 'lead_source_id']
    for f in required:
        if not data.get(f):
            return jsonify({'error': f'Поле {f} обязательно'}), 400

    manager_id = session['user_id']
    try:
        conn = get_connection()
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO Clients
                (ManagerID, ClientTypeID, LeadSourceID, StatusID,
                 FullName, CompanyName, Phone, Email, Address, FirstContactDate, Notes)
            OUTPUT INSERTED.ClientID
            VALUES (?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?)
        """,
            manager_id,
            data['client_type_id'],
            data['lead_source_id'],
            data['full_name'],
            data.get('company_name'),
            data['phone'],
            data.get('email'),
            data.get('address'),
            data.get('first_contact_date', date.today().isoformat()),
            data.get('notes')
        )
        row = cur.fetchone()
        conn.commit()
        conn.close()
        return jsonify({'client_id': row[0], 'message': 'Клиент создан'}), 201
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/clients/<int:client_id>', methods=['PUT'])
@login_required
def update_client(client_id):
    data = request.get_json()
    try:
        conn = get_connection()
        cur = conn.cursor()

        cur.execute("SELECT ManagerID FROM Clients WHERE ClientID=?", client_id)
        row = cur.fetchone()
        if not row:
            conn.close()
            return jsonify({'error': 'Клиент не найден'}), 404
        if session['role'] == 'manager' and row[0] != session['user_id']:
            conn.close()
            return jsonify({'error': 'Нет доступа'}), 403

        cur.execute("""
            UPDATE Clients SET
                FullName         = ISNULL(?, FullName),
                CompanyName      = ?,
                Phone            = ISNULL(?, Phone),
                Email            = ?,
                Address          = ?,
                ClientTypeID     = ISNULL(?, ClientTypeID),
                LeadSourceID     = ISNULL(?, LeadSourceID),
                StatusID         = ISNULL(?, StatusID),
                FirstContactDate = ISNULL(?, FirstContactDate),
                Notes            = ?
            WHERE ClientID = ?
        """,
            data.get('full_name'),
            data.get('company_name'),
            data.get('phone'),
            data.get('email'),
            data.get('address'),
            data.get('client_type_id'),
            data.get('lead_source_id'),
            data.get('status_id'),
            data.get('first_contact_date'),
            data.get('notes'),
            client_id
        )
        conn.commit()
        conn.close()
        return jsonify({'message': 'Клиент обновлён'})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/clients/<int:client_id>/reassign', methods=['POST'])
@admin_required
def reassign_client(client_id):
    data = request.get_json()
    new_manager_id = data.get('manager_id')
    if not new_manager_id:
        return jsonify({'error': 'Укажите нового менеджера'}), 400
    try:
        conn = get_connection()
        cur = conn.cursor()
        cur.execute("EXEC sp_ReassignClient @ClientID=?, @NewManagerID=?",
                    client_id, new_manager_id)
        conn.commit()
        conn.close()
        return jsonify({'message': 'Клиент перераспределён'})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


# ─── Заметки ─────────────────────────────────────────────────────────────────

@app.route('/api/clients/<int:client_id>/notes', methods=['POST'])
@login_required
def add_note(client_id):
    data = request.get_json()
    if not data.get('note_text'):
        return jsonify({'error': 'Текст заметки обязателен'}), 400
    try:
        conn = get_connection()
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO ClientNotes (ClientID, AuthorID, NoteText)
            OUTPUT INSERTED.NoteID, INSERTED.CreatedAt
            VALUES (?, ?, ?)
        """, client_id, session['user_id'], data['note_text'])
        row = cur.fetchone()
        conn.commit()
        conn.close()
        return jsonify({'note_id': row[0], 'created_at': row[1].isoformat()}), 201
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/notes/<int:note_id>', methods=['DELETE'])
@login_required
def delete_note(note_id):
    try:
        conn = get_connection()
        cur = conn.cursor()
        cur.execute("SELECT AuthorID FROM ClientNotes WHERE NoteID=?", note_id)
        row = cur.fetchone()
        if not row:
            conn.close()
            return jsonify({'error': 'Заметка не найдена'}), 404
        if session['role'] != 'admin' and row[0] != session['user_id']:
            conn.close()
            return jsonify({'error': 'Нет доступа'}), 403
        cur.execute("DELETE FROM ClientNotes WHERE NoteID=?", note_id)
        conn.commit()
        conn.close()
        return jsonify({'message': 'Заметка удалена'})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


# ═══════════════════════════════════════════════════════════════════════════════
# SALES
# ═══════════════════════════════════════════════════════════════════════════════

# Максимально допустимая сумма продажи (ограничение типа numeric в БД)
MAX_SALE_TOTAL = 9_999_999_999.99


@app.route('/api/sales', methods=['POST'])
@manager_required
def create_sale():
    data = request.get_json()
    if not data.get('client_id') or not data.get('items'):
        return jsonify({'error': 'Укажите клиента и товары'}), 400

    manager_id = session['user_id']
    sale_date  = data.get('sale_date', date.today().isoformat())

    # Проверяем итоговую сумму до записи в БД
    try:
        total_amount = sum(
            float(item.get('quantity', 0)) * float(item.get('unit_price', 0))
            for item in data['items']
        )
    except (TypeError, ValueError):
        return jsonify({'error': 'Некорректные данные о товарах'}), 400

    if total_amount > MAX_SALE_TOTAL:
        return jsonify({
            'error': f'Итоговая сумма продажи ({total_amount:,.2f} BYN) превышает допустимый предел. '
                     f'Уменьшите количество или стоимость товаров.'
        }), 400

    try:
        conn = get_connection()
        cur = conn.cursor()

        if session['role'] == 'manager':
            cur.execute("SELECT ManagerID FROM Clients WHERE ClientID=?", data['client_id'])
            row = cur.fetchone()
            if not row or row[0] != manager_id:
                conn.close()
                return jsonify({'error': 'Нет доступа к этому клиенту'}), 403

        # Вставляем продажу напрямую (без OUTPUT — есть триггер на таблице Sales)
        # Используем SET NOCOUNT ON чтобы избежать проблем с триггером
        cur.execute("""
            SET NOCOUNT ON;
            INSERT INTO Sales (ClientID, ManagerID, SaleDate, Notes)
            VALUES (?, ?, ?, ?);
            SELECT CAST(SCOPE_IDENTITY() AS INT);
        """, data['client_id'], manager_id, sale_date, data.get('notes'))
        row = cur.fetchone()
        sale_id = int(row[0])

        for item in data['items']:
            cur.execute("""
                INSERT INTO SaleItems (SaleID, ProductID, Quantity, UnitPrice)
                VALUES (?, ?, ?, ?)
            """, sale_id, item['product_id'], item['quantity'], item['unit_price'])
        # TotalAmount и TotalPurchases обновляются триггерами автоматически

        conn.commit()
        conn.close()
        return jsonify({'sale_id': sale_id, 'message': 'Продажа создана'}), 201
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/sales/<int:sale_id>', methods=['GET'])
@login_required
def get_sale(sale_id):
    try:
        conn = get_connection()
        cur = conn.cursor()
        cur.execute("""
            SELECT s.SaleID, s.SaleDate, s.TotalAmount, s.Notes,
                   c.FullName AS ClientName, c.ClientID,
                   u.FullName AS ManagerName
            FROM Sales s
            INNER JOIN Clients c ON s.ClientID  = c.ClientID
            INNER JOIN Users   u ON s.ManagerID = u.UserID
            WHERE s.SaleID = ?
        """, sale_id)
        row = cur.fetchone()
        if not row:
            conn.close()
            return jsonify({'error': 'Продажа не найдена'}), 404
        sale = row_to_dict(cur, row)

        cur.execute("""
            SELECT si.SaleItemID, si.Quantity, si.UnitPrice, si.LineTotal,
                   p.ProductName, p.Unit, p.SKU
            FROM SaleItems si
            INNER JOIN Products p ON si.ProductID = p.ProductID
            WHERE si.SaleID = ?
        """, sale_id)
        sale['items'] = rows_to_list(cur, cur.fetchall())
        conn.close()
        return jsonify(sale)
    except Exception as e:
        return jsonify({'error': str(e)}), 500


# ═══════════════════════════════════════════════════════════════════════════════
# PRODUCTS
# ═══════════════════════════════════════════════════════════════════════════════

@app.route('/api/products', methods=['GET'])
@login_required
def get_products():
    try:
        conn = get_connection()
        cur = conn.cursor()
        cur.execute("""
            SELECT p.ProductID, p.ProductName, p.SKU, p.Unit, p.Price,
                   pc.CategoryName, p.IsActive
            FROM Products p
            INNER JOIN ProductCategories pc ON p.CategoryID = pc.CategoryID
            WHERE p.IsActive = 1
            ORDER BY pc.CategoryName, p.ProductName
        """)
        rows = cur.fetchall()
        conn.close()
        return jsonify(rows_to_list(cur, rows))
    except Exception as e:
        return jsonify({'error': str(e)}), 500


# ═══════════════════════════════════════════════════════════════════════════════
# USERS / MANAGERS (Admin only)
# ═══════════════════════════════════════════════════════════════════════════════

@app.route('/api/managers', methods=['GET'])
@login_required
def get_managers():
    try:
        conn = get_connection()
        cur = conn.cursor()
        cur.execute("""
            SELECT u.UserID, u.Login, u.FullName, u.Email, u.Phone,
                   u.IsActive, u.CreatedAt, u.LastLoginAt,
                   (SELECT COUNT(*) FROM Clients c WHERE c.ManagerID = u.UserID) AS ClientCount,
                   ISNULL((SELECT SUM(s.TotalAmount) FROM Sales s WHERE s.ManagerID = u.UserID
                            AND YEAR(s.SaleDate) = YEAR(GETDATE())
                            AND MONTH(s.SaleDate) = MONTH(GETDATE())), 0) AS MonthlySales
            FROM Users u
            INNER JOIN Roles r ON u.RoleID = r.RoleID
            WHERE r.RoleName = 'manager'
            ORDER BY u.FullName
        """)
        rows = cur.fetchall()
        conn.close()
        return jsonify(rows_to_list(cur, rows))
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/managers', methods=['POST'])
@admin_required
def create_manager():
    data = request.get_json()
    required = ['login', 'password', 'full_name']
    for f in required:
        if not data.get(f):
            return jsonify({'error': f'Поле {f} обязательно'}), 400

    pwd_hash = hash_password(data['password'])
    try:
        conn = get_connection()
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO Users (RoleID, Login, PasswordHash, FullName, Email, Phone)
            OUTPUT INSERTED.UserID
            SELECT r.RoleID, ?, ?, ?, ?, ?
            FROM Roles r WHERE r.RoleName = 'manager'
        """, data['login'], pwd_hash, data['full_name'],
             data.get('email'), data.get('phone'))
        row = cur.fetchone()
        conn.commit()
        conn.close()
        return jsonify({'user_id': row[0], 'message': 'Менеджер создан'}), 201
    except pyodbc.IntegrityError:
        return jsonify({'error': 'Логин уже занят'}), 409
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/managers/<int:user_id>/toggle', methods=['POST'])
@admin_required
def toggle_manager(user_id):
    data = request.get_json()
    is_active = data.get('is_active')
    if is_active is None:
        return jsonify({'error': 'Укажите is_active'}), 400
    try:
        conn = get_connection()
        cur = conn.cursor()
        cur.execute("EXEC sp_ToggleUserActive @UserID=?, @IsActive=?",
                    user_id, 1 if is_active else 0)
        conn.commit()
        conn.close()
        status = 'разблокирован' if is_active else 'заблокирован'
        return jsonify({'message': f'Пользователь {status}'})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/managers/<int:user_id>', methods=['PUT'])
@admin_required
def update_manager(user_id):
    data = request.get_json()
    try:
        conn = get_connection()
        cur = conn.cursor()
        if data.get('password'):
            pwd_hash = hash_password(data['password'])
            cur.execute("""
                UPDATE Users SET
                    FullName     = ISNULL(?, FullName),
                    Email        = ?,
                    Phone        = ?,
                    PasswordHash = ?
                WHERE UserID = ?
            """, data.get('full_name'), data.get('email'),
                 data.get('phone'), pwd_hash, user_id)
        else:
            cur.execute("""
                UPDATE Users SET
                    FullName = ISNULL(?, FullName),
                    Email    = ?,
                    Phone    = ?
                WHERE UserID = ?
            """, data.get('full_name'), data.get('email'),
                 data.get('phone'), user_id)
        conn.commit()
        conn.close()
        return jsonify({'message': 'Менеджер обновлён'})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


# ═══════════════════════════════════════════════════════════════════════════════
# СПРАВОЧНИКИ
# ═══════════════════════════════════════════════════════════════════════════════

@app.route('/api/references', methods=['GET'])
@login_required
def get_references():
    try:
        conn = get_connection()
        cur = conn.cursor()

        cur.execute("SELECT ClientTypeID, TypeName FROM ClientTypes ORDER BY ClientTypeID")
        client_types = rows_to_list(cur, cur.fetchall())

        cur.execute("SELECT LeadSourceID, SourceName FROM LeadSources ORDER BY LeadSourceID")
        lead_sources = rows_to_list(cur, cur.fetchall())

        cur.execute("SELECT StatusID, StatusName FROM ClientStatuses ORDER BY StatusID")
        statuses = rows_to_list(cur, cur.fetchall())

        cur.execute("SELECT CategoryID, CategoryName FROM ProductCategories ORDER BY CategoryID")
        categories = rows_to_list(cur, cur.fetchall())

        conn.close()
        return jsonify({
            'client_types': client_types,
            'lead_sources': lead_sources,
            'statuses':     statuses,
            'categories':   categories,
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500


# ═══════════════════════════════════════════════════════════════════════════════
# HEALTH CHECK
# ═══════════════════════════════════════════════════════════════════════════════

@app.route('/api/health', methods=['GET'])
def health():
    try:
        conn = get_connection()
        conn.close()
        return jsonify({'status': 'ok', 'db': 'connected'})
    except Exception as e:
        return jsonify({'status': 'error', 'db': str(e)}), 500


if __name__ == '__main__':
    print("=" * 50)
    print("  FSN GALLERY CRM — Запуск сервера")
    print("=" * 50)
    print(f"  Откройте в браузере: http://localhost:5000")
    print(f"  Для остановки нажмите Ctrl+C")
    print("=" * 50)
    app.run(debug=False, host='0.0.0.0', port=5000)
