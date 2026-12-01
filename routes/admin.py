import hmac
import os
import re
import secrets
import uuid
from decimal import Decimal, InvalidOperation
from pathlib import Path

import pyodbc
from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, session, url_for
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash

from database.connection import get_connection
from database.order_repository import (
    OrderNotFoundError,
    OrderPermissionError,
    ORDER_STATUS_OPTIONS,
    OrderStatusTransitionError,
    update_order_status as transition_order,
)
from database.product_repository import (
    RESERVED_STOCK_SQL,
    get_admin_products,
)
from database.utils import rows_to_dicts


admin_bp = Blueprint("admin", __name__, url_prefix="/admin")
ORDER_STATUSES = tuple(ORDER_STATUS_OPTIONS)


@admin_bp.before_request
def load_admin():
    user_id = session.get("admin_user_id")
    if not user_id:
        return redirect(url_for("login", next=request.full_path))

    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """--sql
            SELECT user_id, full_name, username, role, is_active
            FROM Users
            WHERE user_id = ?;
            """,
            (user_id,),
        )
        user = cursor.fetchone()
    finally:
        conn.close()

    if not user or user[3] != 1 or not user[4]:
        session.pop("admin_user_id", None)
        flash("Tài khoản không còn quyền truy cập trang quản trị.", "error")
        return redirect(url_for("login"))

    unavailable_admin_tasks = {
        "admin.new_product",
        "admin.edit_product",
        "admin.delete_product",
        "admin.set_product_visibility",
        "admin.categories",
        "admin.edit_category",
        "admin.orders",
        "admin.order_invoice",
        "admin.update_order_status",
    }
    if request.endpoint in unavailable_admin_tasks:
        abort(404)

    g.admin_user = {
        "user_id": user[0],
        "full_name": user[1],
        "username": user[2],
    }
    session.setdefault("csrf_token", secrets.token_urlsafe(32))
    if request.method == "POST" and not hmac.compare_digest(
        session["csrf_token"].encode(), request.form.get("csrf_token", "").encode()
    ):
        abort(400, description="Yêu cầu không hợp lệ hoặc đã hết hạn.")


@admin_bp.app_context_processor
def provide_csrf_token():
    return {"csrf_token": session.get("csrf_token", "")}


def _render_admin(template_name, **context):
    return render_template(f"admin/{template_name}", **context)


def _categories(active_only=False):
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """--sql
            SELECT category_id, category_name, slug, image_url, is_active
            FROM Categories
            WHERE (? = 0 OR is_active = 1)
            ORDER BY category_name ASC;
            """,
            (0 if not active_only else 1,),
        )
        return rows_to_dicts(cursor)
    finally:
        conn.close()


def _save_product_image(cursor, product_id, image_url):
    if not image_url:
        return
    cursor.execute(
        "SELECT TOP 1 image_id FROM ProductImages WHERE product_id = ? AND is_primary = 1;",
        (product_id,),
    )
    existing_image = cursor.fetchone()
    if existing_image:
        cursor.execute(
            "UPDATE ProductImages SET image_url = ? WHERE image_id = ?;",
            (image_url, existing_image[0]),
        )
    else:
        cursor.execute(
            """--sql
            INSERT INTO ProductImages (product_id, image_url, is_primary)
            VALUES (?, ?, 1);
            """,
            (product_id, image_url),
        )


ALLOWED_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "webp", "gif"}


def _save_uploaded_image(upload, folder, label):
    if not upload or not upload.filename:
        return None

    filename = secure_filename(upload.filename)
    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if extension not in ALLOWED_IMAGE_EXTENSIONS:
        raise ValueError(
            f"Ảnh {label} phải có định dạng PNG, JPG, JPEG, WEBP hoặc GIF."
        )

    header = upload.stream.read(12)
    upload.stream.seek(0)
    signatures = {
        "png": header.startswith(b"\x89PNG\r\n\x1a\n"),
        "jpg": header.startswith(b"\xff\xd8\xff"),
        "jpeg": header.startswith(b"\xff\xd8\xff"),
        "gif": header.startswith((b"GIF87a", b"GIF89a")),
        "webp": header[:4] == b"RIFF" and header[8:12] == b"WEBP",
    }
    if not signatures[extension]:
        raise ValueError("Nội dung ảnh không khớp với định dạng tệp.")
    unique_name = f"{uuid.uuid4().hex}.{extension}"
    upload_dir = os.path.join(current_app.static_folder, "images", folder)
    os.makedirs(upload_dir, exist_ok=True)
    destination = Path(upload_dir, unique_name)
    try:
        upload.save(destination)
    except Exception:
        destination.unlink(missing_ok=True)
        raise
    return f"images/{folder}/{unique_name}"


def _save_category(category_id, category, name, slug, is_active, image_upload):
    if (not name or len(name.encode("utf-16-le")) > 200 or len(slug) > 100
            or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug)):
        raise ValueError("Tên danh mục tối đa 100 ký tự. Slug dùng chữ thường, số và dấu gạch ngang.")
    if slug in {"search", "cart", "checkout", "login", "register", "logout", "account", "forgot-password", "admin", "staff", "static"}:
        raise ValueError("Slug trùng với đường dẫn của cửa hàng.")
    uploaded = None
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT category_id FROM Categories WITH (UPDLOCK, HOLDLOCK) WHERE slug = ? AND category_id <> ?;",
            (slug, category_id or 0),
        )
        if cursor.fetchone():
            return False

        uploaded = _save_uploaded_image(image_upload, "categories", "danh mục")
        if category_id is None:
            cursor.execute(
                """--sql
                INSERT INTO Categories (category_name, slug, image_url, is_active)
                VALUES (?, ?, ?, ?);
                """,
                (name, slug, uploaded, is_active),
            )
        else:
            cursor.execute(
                """--sql
                UPDATE Categories
                SET category_name = ?, slug = ?, image_url = COALESCE(?, image_url), is_active = ?
                WHERE category_id = ?;
                """,
                (name, slug, uploaded, is_active, category_id),
            )
            if cursor.rowcount != 1:
                abort(404)
        conn.commit()
        return True
    except Exception:
        conn.rollback()
        if uploaded:
            Path(current_app.static_folder, uploaded).unlink(missing_ok=True)
        raise
    finally:
        conn.close()


def _product_form_data(form):
    try:
        category_id = int(form.get("category_id", ""))
        price = Decimal(form.get("price", ""))
        stock_quantity = int(form.get("stock_quantity", ""))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError("Danh mục, giá bán hoặc số lượng tồn kho không hợp lệ.")

    if not price.is_finite() or price > Decimal("9999999999999999.99"):
        raise ValueError("Giá bán vượt quá giới hạn cho phép.")
    if price < 0 or stock_quantity < 0:
        raise ValueError("Giá bán và số lượng tồn kho không được âm.")

    if not 0 < category_id <= 2147483647 or stock_quantity > 2147483647:
        raise ValueError("Danh mục hoặc tồn kho vượt giới hạn cho phép.")
    cent_price = price.quantize(Decimal("0.01"))
    if price != cent_price:
        raise ValueError("Giá bán chỉ được có tối đa hai chữ số thập phân.")
    if not form.get("product_name", "").strip():
        raise ValueError("Vui lòng nhập tên sản phẩm.")
    for field, limit in (("product_name", 200), ("color", 50), ("ram", 20), ("rom", 20), ("charger_power", 20)):
        if len(form.get(field, "").strip().encode("utf-16-le")) > limit * 2:
            raise ValueError("Tên hoặc thông số sản phẩm vượt độ dài cho phép.")
    image_url = form.get("image_url", "").strip()
    if image_url and (
        len(image_url) > 255 or ".." in image_url.split("/")
        or not re.fullmatch(r"images/[A-Za-z0-9_./ -]+\.(?:png|jpe?g|webp|gif)", image_url, re.I)
    ):
        raise ValueError("Đường dẫn ảnh sản phẩm không hợp lệ.")

    return (
        category_id,
        form.get("product_name", "").strip(),
        form.get("color", "").strip() or None,
        form.get("description", "").strip() or None,
        cent_price,
        stock_quantity,
        form.get("ram", "").strip() or None,
        form.get("rom", "").strip() or None,
        form.get("charger_power", "").strip() or None,
        image_url,
    )


def _persist_product(form, upload, product_id=None):
    data = _product_form_data(form)
    uploaded = None
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT category_id FROM Categories WITH (HOLDLOCK) WHERE category_id = ? AND is_active = 1;",
            (data[0],),
        )
        if not cursor.fetchone():
            raise ValueError("Danh mục đã chọn không tồn tại hoặc đang bị ẩn.")
        if product_id is not None:
            cursor.execute(
                "SELECT stock_quantity FROM Products WITH (UPDLOCK, ROWLOCK) WHERE product_id = ?;",
                (product_id,),
            )
            current = cursor.fetchone()
            if not current:
                abort(404)
            if form.get("original_stock") != str(current[0]):
                raise ValueError("Tồn kho đã thay đổi. Hãy tải lại sản phẩm trước khi lưu.")
            cursor.execute(
                f"SELECT {RESERVED_STOCK_SQL} FROM Products p WHERE p.product_id = ?;",
                (product_id,),
            )
            if data[5] < cursor.fetchone()[0]:
                raise ValueError("Tồn kho mới thấp hơn số lượng đã được giữ cho đơn hàng.")
        cursor.execute(
            """SELECT TOP 1 product_id FROM Products WITH (UPDLOCK, HOLDLOCK)
               WHERE category_id = ? AND product_name = ? AND ISNULL(color, '') = ?
                 AND ISNULL(ram, '') = ? AND ISNULL(rom, '') = ? AND ISNULL(charger_power, '') = ?
                 AND product_id <> ?;""",
            (data[0], data[1], data[2] or "", data[6] or "", data[7] or "", data[8] or "", product_id or 0),
        )
        if cursor.fetchone():
            raise ValueError("Phiên bản sản phẩm này đã tồn tại.")
        if product_id is None:
            cursor.execute(
                """INSERT INTO Products (category_id, product_name, color, description, price,
                       stock_quantity, ram, rom, charger_power)
                   OUTPUT INSERTED.product_id VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);""",
                data[:9],
            )
            product_id = cursor.fetchone()[0]
        else:
            cursor.execute(
                """UPDATE Products SET category_id = ?, product_name = ?, color = ?, description = ?,
                       price = ?, stock_quantity = ?, ram = ?, rom = ?, charger_power = ?
                   WHERE product_id = ?;""",
                (*data[:9], product_id),
            )
        uploaded = _save_uploaded_image(upload, "products", "sản phẩm")
        _save_product_image(cursor, product_id, uploaded or data[9])
        conn.commit()
    except Exception:
        conn.rollback()
        if uploaded:
            Path(current_app.static_folder, uploaded).unlink(missing_ok=True)
        raise
    finally:
        conn.close()


def _product_categories():
    return [category for category in _categories() if category["is_active"]]


@admin_bp.route("/")
def dashboard():
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """--sql
            SELECT
                (SELECT COUNT(*) FROM Users WHERE role = 3 AND is_active = 1) AS customers,
                (SELECT ISNULL(SUM(total_amount), 0) FROM Orders
                    WHERE order_status = N'Đã giao'
                    AND CAST(order_date AS DATE) = CAST(GETDATE() AS DATE)) AS revenue_today,
                (SELECT ISNULL(SUM(total_amount), 0) FROM Orders
                    WHERE order_status = N'Đã giao'
                    AND YEAR(order_date) = YEAR(GETDATE())
                    AND MONTH(order_date) = MONTH(GETDATE())) AS revenue_month,
                (SELECT ISNULL(SUM(total_amount), 0) FROM Orders
                    WHERE order_status = N'Đã giao'
                    AND YEAR(order_date) = YEAR(GETDATE())) AS revenue_year;
            """
        )
        stats = rows_to_dicts(cursor)[0]
        products = get_admin_products(include_all=True)
        cursor.execute(
            """--sql
            SELECT
                DATEFROMPARTS(YEAR(order_date), MONTH(order_date), 1) AS month_start,
                SUM(total_amount) AS revenue
            FROM Orders
            WHERE order_status = N'Đã giao'
                AND order_date >= DATEADD(
                    MONTH, -5, DATEFROMPARTS(YEAR(GETDATE()), MONTH(GETDATE()), 1)
                )
            GROUP BY DATEFROMPARTS(YEAR(order_date), MONTH(order_date), 1)
            ORDER BY month_start ASC;
            """
        )
        monthly_revenue = rows_to_dicts(cursor)
        for month in monthly_revenue:
            month["month_label"] = (
                f"Tháng {month['month_start'].month}/{month['month_start'].year}"
            )
    finally:
        conn.close()

    return _render_admin(
        "dashboard.html",
        title="Tổng quan",
        stats=stats,
        product_count=len(products),
        total_stock=sum(product["stock_quantity"] for product in products),
        monthly_revenue=monthly_revenue,
        revenue_max=max((item["revenue"] for item in monthly_revenue), default=0),
        active_nav="dashboard",
    )


@admin_bp.route("/products")
def products():
    search = request.args.get("q", "").strip()
    product_rows = get_admin_products(search, include_all=True)
    return _render_admin(
        "products.html",
        title="Sản phẩm",
        products=product_rows,
        product_count=len(product_rows),
        total_stock=sum(product["stock_quantity"] for product in product_rows),
        search=search,
        active_nav="products",
    )


@admin_bp.route("/products/new", methods=["GET", "POST"])
def new_product():
    if request.method == "POST":
        try:
            _persist_product(request.form, request.files.get("image_file"))
        except ValueError as error:
            flash(str(error), "error")
        else:
            flash("Đã thêm sản phẩm.", "success")
            return redirect(url_for("admin.products"))

    return _render_admin(
        "product_form.html",
        title="Thêm sản phẩm",
        product=None,
        categories=_product_categories(),
        active_nav="products",
    )


@admin_bp.route("/products/<int:product_id>/edit", methods=["GET", "POST"])
def edit_product(product_id):
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """--sql
            SELECT p.*, img.image_url
            FROM Products AS p
            OUTER APPLY (
                SELECT TOP 1 pi.image_url
                FROM ProductImages AS pi
                WHERE pi.product_id = p.product_id
                ORDER BY pi.is_primary DESC, pi.image_id ASC
            ) AS img
            WHERE p.product_id = ?;
            """,
            (product_id,),
        )
        product_rows = rows_to_dicts(cursor)
    finally:
        conn.close()
    if not product_rows:
        abort(404)
    product = product_rows[0]

    if request.method == "POST":
        try:
            _persist_product(request.form, request.files.get("image_file"), product_id)
        except ValueError as error:
            flash(str(error), "error")
        else:
            flash("Đã cập nhật sản phẩm.", "success")
            return redirect(url_for("admin.products"))

    return _render_admin(
        "product_form.html",
        title="Chỉnh sửa sản phẩm",
        product=product,
        categories=_product_categories(),
        active_nav="products",
    )


@admin_bp.post("/products/<int:product_id>/delete")
def delete_product(product_id):
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT product_id FROM Products WITH (UPDLOCK, HOLDLOCK) WHERE product_id = ?;",
            (product_id,),
        )
        if not cursor.fetchone():
            abort(404)

        cursor.execute(
            """--sql
            SELECT TOP 1 order_id
            FROM OrderDetails WITH (UPDLOCK, HOLDLOCK)
            WHERE product_id = ?;
            """,
            (product_id,),
        )
        if cursor.fetchone():
            conn.rollback()
            flash(
                "Không thể xóa sản phẩm đã có trong đơn hàng. Bạn có thể ẩn sản phẩm.",
                "error",
            )
            return redirect(
                url_for("admin.products", q=request.args.get("q") or None)
            )

        cursor.execute("DELETE FROM ProductImages WHERE product_id = ?;", (product_id,))
        cursor.execute("DELETE FROM Products WHERE product_id = ?;", (product_id,))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    flash("Đã xóa sản phẩm.", "success")
    return redirect(url_for("admin.products", q=request.args.get("q") or None))


@admin_bp.post("/products/<int:product_id>/visibility")
def set_product_visibility(product_id):
    desired_state = request.form.get("is_active")
    if desired_state not in {"0", "1"}:
        abort(400, description="Trạng thái hiển thị sản phẩm không hợp lệ.")

    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE Products SET is_active = ? WHERE product_id = ?;",
            (int(desired_state), product_id),
        )
        if cursor.rowcount == 0:
            abort(404)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    flash(
        "Đã hiển thị sản phẩm trên cửa hàng."
        if desired_state == "1"
        else "Đã ẩn sản phẩm khỏi cửa hàng.",
        "success",
    )
    return redirect(url_for("admin.products", q=request.args.get("q") or None))


@admin_bp.route("/categories")
def categories():
    return _render_admin(
        "categories.html",
        title="Danh mục",
        category_rows=_categories(),
        active_nav="categories",
    )


@admin_bp.route("/categories/new", methods=["GET", "POST"])
@admin_bp.route("/categories/<int:category_id>/edit", methods=["GET", "POST"])
def edit_category(category_id=None):
    category = None
    if category_id is not None:
        conn = get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute(
                """--sql
                SELECT category_id, category_name, slug, image_url, is_active
                FROM Categories WHERE category_id = ?;
                """,
                (category_id,),
            )
            category_rows = rows_to_dicts(cursor)
        finally:
            conn.close()
        if not category_rows:
            abort(404)
        category = category_rows[0]

    if request.method == "POST":
        name = request.form.get("category_name", "").strip()
        slug = request.form.get("slug", "").strip()
        is_active = 1 if request.form.get("is_active") == "1" else 0
        if not name or not slug:
            flash("Tên danh mục và slug không được để trống.", "error")
        else:
            try:
                saved = _save_category(
                    category_id,
                    category,
                    name,
                    slug,
                    is_active,
                    request.files.get("image_file"),
                )
            except ValueError as error:
                flash(str(error), "error")
            else:
                if saved:
                    flash("Đã lưu danh mục.", "success")
                    return redirect(url_for("admin.categories"))
                flash("Slug này đã được sử dụng.", "error")

    return _render_admin(
        "category_form.html",
        title="Thêm danh mục" if category_id is None else "Chỉnh sửa danh mục",
        category=category,
        active_nav="categories",
    )


@admin_bp.route("/orders")
def orders():
    search = request.args.get("q", "").strip()
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """--sql
            SELECT TOP 250 o.order_id, u.full_name, u.phone, o.order_date,
                o.total_amount, o.payment_method, o.shipping_address, o.order_status
            FROM Orders AS o
            JOIN Users AS u ON u.user_id = o.user_id
            WHERE (? = N'' OR u.full_name LIKE N'%' + ? + N'%'
                OR CONVERT(NVARCHAR(20), o.order_id) LIKE N'%' + ? + N'%')
                AND o.order_status <> N'Đã hủy'
            ORDER BY o.order_date DESC, o.order_id DESC;
            """,
            (search, search, search),
        )
        order_rows = rows_to_dicts(cursor)
    finally:
        conn.close()
    return _render_admin(
        "orders.html",
        title="Đơn hàng",
        orders=order_rows,
        statuses=ORDER_STATUSES,
        status_options=ORDER_STATUS_OPTIONS,
        search=search,
        active_nav="orders",
    )


@admin_bp.route("/orders/<int:order_id>/invoice")
def order_invoice(order_id):
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """--sql
            SELECT o.order_id, o.order_date, o.total_amount, o.payment_method,
                o.payment_status, o.shipping_address, o.shipping_fee, o.order_status,
                o.note, u.full_name, u.phone, u.email
            FROM Orders AS o
            JOIN Users AS u ON u.user_id = o.user_id
            WHERE o.order_id = ?;
            """,
            (order_id,),
        )
        order_rows = rows_to_dicts(cursor)
        if not order_rows:
            abort(404)
        cursor.execute(
            """--sql
            SELECT p.product_name, p.color, d.quantity, d.unit_price,
                d.engraving_text,
                d.quantity * d.unit_price AS line_total
            FROM OrderDetails AS d
            JOIN Products AS p ON p.product_id = d.product_id
            WHERE d.order_id = ?
            ORDER BY p.product_name ASC;
            """,
            (order_id,),
        )
        items = rows_to_dicts(cursor)
    finally:
        conn.close()
    return _render_admin(
        "invoice.html",
        title=f"Hóa đơn #{order_id}",
        order=order_rows[0],
        items=items,
        active_nav="orders",
    )


@admin_bp.post("/orders/<int:order_id>/status")
def update_order_status(order_id):
    status = request.form.get("order_status", "")
    if status not in ORDER_STATUSES:
        abort(400, description="Trạng thái đơn hàng không hợp lệ.")
    conn = get_connection()
    try:
        cursor = conn.cursor()
        transition_order(cursor, order_id, status, actor_id=g.admin_user["user_id"])
        conn.commit()
    except OrderPermissionError:
        conn.rollback()
        abort(403)
    except OrderNotFoundError:
        conn.rollback()
        abort(404)
    except OrderStatusTransitionError as error:
        conn.rollback()
        flash(str(error), "error")
        return redirect(url_for("admin.orders"))
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    if status == "Đã hủy":
        flash("Đơn hàng đã được hủy", "success")
    else:
        flash("Đã cập nhật trạng thái đơn hàng.", "success")
    return redirect(url_for("admin.orders"))


@admin_bp.route("/users")
def users():
    role_filter = request.args.get("role", "all")
    role_values = {"all": None, "1": 1, "2": 2, "3": 3}
    if role_filter not in role_values:
        abort(400, description="Vai trò người dùng không hợp lệ.")

    return _render_users(
        role=role_values[role_filter],
        title="Người dùng",
        active_nav="users",
        role_filter=role_filter,
    )


def _render_users(role, title, active_nav, role_filter="all"):
    search = request.args.get("q", "").strip()
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """--sql
            SELECT user_id, full_name, phone, email, username, role, is_active, created_at
            FROM Users
            WHERE (? = 0 OR role = ?)
                AND (? = N'' OR full_name LIKE N'%' + ? + N'%'
                    OR username LIKE N'%' + ? + N'%')
            ORDER BY created_at DESC, user_id DESC;
            """,
            (0 if role is None else 1, role or 0, search, search, search),
        )
        user_rows = rows_to_dicts(cursor)
    finally:
        conn.close()
    return _render_admin(
        "users.html",
        title=title,
        users=user_rows,
        search=search,
        role_filter=role_filter,
        active_nav=active_nav,
    )


def _valid_user_fields(full_name, username, email, phone, address):
    return (
        bool(full_name) and len(full_name.encode("utf-16-le")) <= 200
        and re.fullmatch(r"[A-Za-z0-9_.-]{1,50}", username)
        and (not email or (len(email) <= 100 and re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email)))
        and (not phone or (re.fullmatch(r"[0-9+()\- ]{1,15}", phone)
                           and 7 <= sum(ch.isdigit() for ch in phone) <= 15))
        and (not address or len(address.encode("utf-16-le")) <= 510)
    )


def _lock_admins(cursor):
    # Serialize permission changes and revalidate the actor inside the write transaction.
    cursor.execute("SELECT user_id FROM Users WITH (UPDLOCK, HOLDLOCK) WHERE role = 1 AND is_active = 1 ORDER BY user_id;")
    if g.admin_user["user_id"] not in {row[0] for row in cursor.fetchall()}:
        abort(403)


@admin_bp.route("/users/new", methods=["GET", "POST"])
def new_user():
    form_values = {
        "full_name": "",
        "username": "",
        "email": "",
        "phone": "",
        "address": "",
        "role": 3,
    }
    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        email = request.form.get("email", "").strip() or None
        phone = request.form.get("phone", "").strip() or None
        address = request.form.get("address", "").strip() or None
        form_values.update(
            full_name=full_name,
            username=username,
            email=email or "",
            phone=phone or "",
            address=address or "",
        )
        try:
            role = int(request.form.get("role", "3"))
            if role not in (1, 2, 3):
                raise ValueError
        except ValueError:
            flash("Vai trò người dùng không hợp lệ.", "error")
        else:
            form_values["role"] = role
            if not _valid_user_fields(full_name, username, email, phone, address) or not password:
                flash("Vui lòng kiểm tra lại thông tin người dùng.", "error")
            elif len(password) < 8:
                flash("Mật khẩu phải có ít nhất 8 ký tự.", "error")
            else:
                conn = get_connection()
                try:
                    cursor = conn.cursor()
                    _lock_admins(cursor)
                    cursor.execute(
                        """--sql
                        SELECT user_id FROM Users
                        WHERE username = ? OR (? IS NOT NULL AND email = ?);
                        """,
                        (username, email, email),
                    )
                    if cursor.fetchone():
                        flash(
                            "Tên đăng nhập hoặc email đã được sử dụng.",
                            "error",
                        )
                    else:
                        cursor.execute(
                            """--sql
                            INSERT INTO Users (
                                full_name, phone, email, address, username,
                                password_hash, role, is_active
                            )
                            VALUES (?, ?, ?, ?, ?, ?, ?, 1);
                            """,
                            (
                                full_name,
                                phone,
                                email,
                                address,
                                username,
                                generate_password_hash(password),
                                role,
                            ),
                        )
                        conn.commit()
                        flash("Đã thêm người dùng.", "success")
                        return redirect(url_for("admin.users"))
                except pyodbc.IntegrityError:
                    conn.rollback()
                    flash(
                        "Tên đăng nhập hoặc email đã được sử dụng.",
                        "error",
                    )
                except Exception:
                    conn.rollback()
                    raise
                finally:
                    conn.close()
    return _render_admin(
        "user_form.html",
        title="Thêm người dùng",
        user=None,
        form_values=form_values,
        active_nav="users",
    )


@admin_bp.route("/users/<int:user_id>/edit", methods=["GET", "POST"])
def edit_user(user_id):
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """--sql
            SELECT user_id, full_name, phone, email, address, username, role, is_active
            FROM Users WHERE user_id = ?;
            """,
            (user_id,),
        )
        user_rows = rows_to_dicts(cursor)
    finally:
        conn.close()
    if not user_rows:
        abort(404)
    user = user_rows[0]

    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip() or None
        phone = request.form.get("phone", "").strip() or None
        address = request.form.get("address", "").strip() or None
        password = request.form.get("password", "")
        is_active = 1 if request.form.get("is_active") == "1" else 0
        try:
            role = int(request.form.get("role", "3"))
            if role not in (1, 2, 3):
                raise ValueError
        except ValueError:
            flash("Vai trò người dùng không hợp lệ.", "error")
        else:
            if not _valid_user_fields(full_name, username, email, phone, address):
                flash("Vui lòng kiểm tra lại thông tin người dùng.", "error")
            elif password and len(password) < 8:
                flash("Mật khẩu mới phải có ít nhất 8 ký tự.", "error")
            elif user_id == g.admin_user["user_id"] and (role != 1 or not is_active):
                flash("Không thể gỡ quyền quản trị hoặc khóa tài khoản đang sử dụng.", "error")
            else:
                conn = get_connection()
                try:
                    cursor = conn.cursor()
                    _lock_admins(cursor)
                    cursor.execute(
                        "SELECT user_id FROM Users WHERE (username = ? OR email = ?) AND user_id <> ?;",
                        (username, email, user_id),
                    )
                    if cursor.fetchone():
                        flash("Tên đăng nhập hoặc email đã được sử dụng.", "error")
                    else:
                        if user["role"] == 1 and (role != 1 or not is_active):
                            cursor.execute(
                                """--sql
                                SELECT COUNT(*) FROM Users
                                WHERE role = 1 AND is_active = 1 AND user_id <> ?;
                                """,
                                (user_id,),
                            )
                            if cursor.fetchone()[0] == 0:
                                flash("Không thể khóa hoặc gỡ quyền quản trị viên cuối cùng.", "error")
                                return _render_user_form(user)

                        cursor.execute(
                            """--sql
                            UPDATE Users
                            SET full_name = ?, phone = ?, email = ?, address = ?,
                                username = ?, role = ?, is_active = ?
                            WHERE user_id = ?;
                            """,
                            (full_name, phone, email, address, username, role, is_active, user_id),
                        )
                        if cursor.rowcount != 1:
                            abort(404)
                        if password:
                            cursor.execute(
                                "UPDATE Users SET password_hash = ? WHERE user_id = ?;",
                                (generate_password_hash(password), user_id),
                            )
                        conn.commit()
                        flash("Đã cập nhật người dùng.", "success")
                        return redirect(url_for("admin.users"))
                except pyodbc.IntegrityError:
                    conn.rollback()
                    flash("Tên đăng nhập hoặc email đã được sử dụng.", "error")
                except Exception:
                    conn.rollback()
                    raise
                finally:
                    conn.close()

    return _render_user_form(user)


@admin_bp.route("/users/<int:user_id>/permissions", methods=["GET", "POST"])
def set_user_role(user_id):
    conn = get_connection()
    try:
        cursor = conn.cursor()
        if request.method == "POST":
            _lock_admins(cursor)
        cursor.execute(
            """--sql
            SELECT user_id, full_name, username, role, is_active
            FROM Users WHERE user_id = ?;
            """,
            (user_id,),
        )
        user = cursor.fetchone()
        if not user:
            abort(404)

        if request.method == "POST":
            try:
                role = int(request.form.get("role", ""))
                if role not in (1, 2, 3):
                    raise ValueError
            except ValueError:
                flash("Vai trò người dùng không hợp lệ.", "error")
            else:
                if user_id == g.admin_user["user_id"] and role != 1:
                    flash("Không thể gỡ quyền quản trị của tài khoản đang sử dụng.", "error")
                else:
                    if user[3] == 1 and user[4] and role != 1:
                        cursor.execute(
                            """--sql
                            SELECT COUNT(*) FROM Users
                            WHERE role = 1 AND is_active = 1 AND user_id <> ?;
                            """,
                            (user_id,),
                        )
                        if cursor.fetchone()[0] == 0:
                            flash(
                                "Không thể gỡ quyền quản trị viên cuối cùng.",
                                "error",
                            )
                            return _render_user_role_form(user)

                    cursor.execute(
                        "UPDATE Users SET role = ? WHERE user_id = ?;",
                        (role, user_id),
                    )
                    conn.commit()
                    flash("Đã cập nhật phân quyền người dùng.", "success")
                    return redirect(url_for("admin.users"))
    finally:
        conn.close()

    return _render_user_role_form(user)


@admin_bp.route("/users/<int:user_id>/delete", methods=["POST"])
def delete_user(user_id):
    conn = get_connection()
    try:
        cursor = conn.cursor()
        _lock_admins(cursor)
        cursor.execute(
            "SELECT user_id, role, is_active, username FROM Users WITH (UPDLOCK, HOLDLOCK) WHERE user_id = ?;",
            (user_id,),
        )
        user = cursor.fetchone()
        if not user:
            abort(404)
        if user_id == g.admin_user["user_id"]:
            flash("Không thể xóa tài khoản quản trị đang sử dụng.", "error")
            return redirect(url_for("admin.users"))

        if user[1] == 1 and user[2]:
            cursor.execute(
                """--sql
                SELECT COUNT(*) FROM Users
                WHERE role = 1 AND is_active = 1 AND user_id <> ?;
                """,
                (user_id,),
            )
            if cursor.fetchone()[0] == 0:
                flash("Không thể xóa quản trị viên cuối cùng.", "error")
                return redirect(url_for("admin.users"))

        cursor.execute("SELECT COUNT(*) FROM Orders WHERE user_id = ?;", (user_id,))
        if cursor.fetchone()[0]:
            flash("Không thể xóa người dùng đã có đơn hàng.", "error")
            return redirect(url_for("admin.users"))

        cursor.execute("DELETE FROM Users WHERE user_id = ?;", (user_id,))
        conn.commit()
        flash("Đã xóa người dùng.", "success")
        return redirect(url_for("admin.users"))
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _render_user_form(user):
    return _render_admin(
        "user_form.html",
        title="Chỉnh sửa người dùng",
        user=user,
        active_nav="users",
    )


def _render_user_role_form(user):
    return _render_admin(
        "user_role_form.html",
        title="Phân quyền người dùng",
        user={
            "user_id": user[0],
            "full_name": user[1],
            "username": user[2],
            "role": user[3],
        },
        active_nav="users",
    )


@admin_bp.route("/revenue")
def revenue():
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """--sql
            SELECT TOP 12
                DATEFROMPARTS(YEAR(order_date), MONTH(order_date), 1) AS month_start,
                COUNT(*) AS order_count,
                SUM(total_amount) AS revenue
            FROM Orders
            WHERE order_status = N'Đã giao'
                AND order_date >= DATEADD(
                    MONTH, -11, DATEFROMPARTS(YEAR(GETDATE()), MONTH(GETDATE()), 1)
                )
            GROUP BY DATEFROMPARTS(YEAR(order_date), MONTH(order_date), 1)
            ORDER BY month_start DESC;
            """
        )
        monthly_sales = rows_to_dicts(cursor)
        cursor.execute(
            """--sql
            SELECT p.product_id, p.product_name, p.ram, p.rom, p.color,
                p.charger_power, SUM(d.quantity) AS quantity_sold,
                SUM(d.quantity * d.unit_price) AS revenue
            FROM Orders AS o
            JOIN OrderDetails AS d ON d.order_id = o.order_id
            JOIN Products AS p ON p.product_id = d.product_id
            WHERE o.order_status = N'Đã giao'
                AND o.order_date >= DATEADD(
                    MONTH, -11, DATEFROMPARTS(YEAR(GETDATE()), MONTH(GETDATE()), 1)
                )
            GROUP BY p.product_id, p.product_name, p.ram, p.rom, p.color,
                p.charger_power
            ORDER BY quantity_sold DESC, revenue DESC, p.product_name ASC;
            """
        )
        product_sales = rows_to_dicts(cursor)
        best_sellers = (
            [
                product
                for product in product_sales
                if product["quantity_sold"] == product_sales[0]["quantity_sold"]
            ]
            if product_sales
            else []
        )
    finally:
        conn.close()
    return _render_admin(
        "revenue.html",
        title="Doanh thu",
        monthly_sales=monthly_sales,
        product_sales=product_sales,
        best_sellers=best_sellers,
        active_nav="revenue",
    )
