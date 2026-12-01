import hmac
import os
import re
import secrets
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import click
import pyodbc
from dotenv import load_dotenv
from flask import Flask, abort, flash, redirect, render_template, request, session, url_for
from itsdangerous import BadSignature, URLSafeSerializer
from werkzeug.security import check_password_hash, generate_password_hash

from database.category_repository import get_categories
from database.connection import get_connection
from database.notification_repository import (
    create_order_notification,
    delete_customer_notification as delete_notification_record,
    get_customer_notifications,
    get_unread_notification_count,
    mark_customer_notifications_read,
)
from database.product_repository import AVAILABLE_STOCK_SQL, get_catalog_products, get_home_products
from database.utils import rows_to_dicts
from routes.admin import admin_bp
from routes.sales import sales_bp

load_dotenv()

APP_NAME = "Apple Store"
PROTECTED_FORM_ENDPOINTS = {
    "login",
    "register",
    "forgot_password",
    "logout",
    "edit_customer_account",
    "add_to_cart",
    "remove_from_cart",
    "update_cart_quantity",
    "checkout",
    "mark_notifications_read",
    "delete_customer_notification",
}
PAYMENT_METHOD_LABELS = {
    "cod": "Thanh toán khi nhận hàng",
    "bank_transfer": "Chuyển khoản ngân hàng",
    "credit_card": "Thẻ tín dụng quốc tế (nhân viên hướng dẫn)",
    "domestic_card": "Thẻ ATM nội địa (nhân viên hướng dẫn)",
    "momo": "Ví MoMo (nhân viên hướng dẫn)",
    "credit_installment": "Trả góp qua thẻ tín dụng",
    "momo_installment": "Trả góp qua MoMo",
}
INSTALLMENT_OPTIONS = {
    "credit_installment": {"3", "6", "9", "12"},
    "momo_installment": {"6", "12", "18", "24"},
}
PHONE_RE = re.compile(r"^[0-9+()\- ]+$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

app = Flask(__name__)
app.register_blueprint(admin_bp)
app.register_blueprint(sales_bp)
if not os.getenv("FLASK_SECRET_KEY", "").strip():
    raise RuntimeError("Cần cấu hình FLASK_SECRET_KEY trong environment hoặc .env trước khi chạy.")
app.config.update(
    SECRET_KEY=os.environ["FLASK_SECRET_KEY"],
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.getenv("SESSION_COOKIE_SECURE", "0") == "1",
    MAX_CONTENT_LENGTH=10 * 1024 * 1024,
)


order_receipt_serializer = URLSafeSerializer(
    app.config["SECRET_KEY"], salt="customer-order-receipt"
)


def format_vnd(price):
    return f"{price:,.0f}".replace(",", ".") + " ₫"


app.jinja_env.filters["vnd"] = format_vnd


@app.template_filter("store_image")
def store_image(path):
    root = Path(app.static_folder)
    if path and not Path(path).drive and not Path(path).is_absolute() and ".." not in Path(path).parts:
        image = (root / path).resolve()
        if image.is_relative_to(root) and image.is_file():
            return url_for("static", filename=image.relative_to(root).as_posix())
    return url_for("static", filename="images/product-placeholder.svg")


def _csrf_token():
    return session.setdefault("csrf_token", secrets.token_urlsafe(32))


def _require_customer_login(next_url, return_url):
    if session.get("customer_user_id") is not None:
        return None

    session["login_next"] = next_url
    flash("Để đặt hàng, vui lòng đăng nhập tài khoản của bạn.", "login_required")
    return redirect(return_url)


def _is_safe_local_redirect(target):
    if not target or not target.startswith("/") or any(ord(ch) < 32 for ch in target):
        return False
    if target.startswith("//") or "\\" in target:
        return False
    parsed_url = urlsplit(target)
    return not parsed_url.netloc and not parsed_url.scheme


def _validate_phone(phone):
    if not phone or len(phone) > 15 or not PHONE_RE.fullmatch(phone):
        return False
    return 7 <= sum(character.isdigit() for character in phone) <= 15


def _nvarchar_length(value):
    return len(value.encode("utf-16-le")) // 2


def _validate_email(email):
    if not email:
        return True
    return len(email) <= 100 and bool(EMAIL_RE.fullmatch(email))


def _render(template_name, **context):
    context.setdefault("store_name", APP_NAME)
    return render_template(template_name, **context)


def _form(template_name, **context):
    context.setdefault("csrf_token", _csrf_token())
    return _render(template_name, **context)


def _clear_auth_session():
    for key in ("checkout_key", "csrf_token", "admin_user_id", "sales_staff_id", "customer_user_id", "login_next"):
        session.pop(key, None)


def _customer_required(message):
    if session.get("customer_user_id") is None:
        flash(message, "error")
        return redirect(url_for("login"))
    return None


def _customer_id_required(message):
    customer = _load_customer_profile()
    if customer is None:
        flash(message, "error")
        return None
    return customer["user_id"]


def _flash_redirect(endpoint, message, category="success", **params):
    flash(message, category)
    return redirect(url_for(endpoint, **params))


def _resolve_payment_method(payment_choice, installment_months=""):
    if payment_choice in INSTALLMENT_OPTIONS:
        if installment_months not in INSTALLMENT_OPTIONS[payment_choice]:
            return None, "Kỳ hạn trả góp không hợp lệ."
        provider = "thẻ tín dụng" if payment_choice == "credit_installment" else "MoMo"
        return f"Trả góp {provider} - {installment_months} tháng", None
    if payment_choice not in PAYMENT_METHOD_LABELS:
        return None, "Phương thức thanh toán không hợp lệ."
    return PAYMENT_METHOD_LABELS[payment_choice], None


@app.after_request
def protect_response(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    if request.endpoint != "static" and (
        request.blueprint in {"admin", "sales"}
        or session.get("customer_user_id") or request.endpoint in PROTECTED_FORM_ENDPOINTS
    ):
        response.cache_control.no_store = True
    return response


@app.context_processor
def provide_categories():
    if request.blueprint == "admin":
        return {"categories": [], "unread_notification_count": 0}

    customer_id = session.get("customer_user_id")
    return {
        "categories": get_categories(),
        "csrf_token": _csrf_token(),
        "unread_notification_count": (
            get_unread_notification_count(customer_id) if customer_id is not None else 0
        ),
    }


@app.before_request
def protect_authentication_forms():
    if request.endpoint in PROTECTED_FORM_ENDPOINTS:
        _csrf_token()
        if request.method == "POST" and not hmac.compare_digest(
            session["csrf_token"].encode(), request.form.get("csrf_token", "").encode()
        ):
            abort(400, description="Yêu cầu không hợp lệ hoặc đã hết hạn.")


@app.route("/")
def home():
    products_by_category = {}
    products = get_home_products()
    for product in products:
        products_by_category.setdefault(product["category_name"], []).append(product)

    featured = next((p for p in products if p["stock_quantity"] > 0), products[0] if products else None)
    return _render("home/index.html", products_by_category=products_by_category, featured=featured)


def _catalog_filters(category_id=None):
    search = request.args.get("q", "").strip()
    sort = request.args.get("sort", "newest")
    if sort not in {"newest", "price_asc", "price_desc", "name"}:
        abort(400, description="Cách sắp xếp không hợp lệ.")

    prices = {}
    for field in ("min_price", "max_price"):
        raw_value = request.args.get(field, "").strip()
        if not raw_value:
            prices[field] = None
            continue
        try:
            value = Decimal(raw_value)
        except InvalidOperation:
            abort(400, description="Khoảng giá không hợp lệ.")
        if not value.is_finite() or value < 0 or value > Decimal("9999999999999999.99"):
            abort(400, description="Khoảng giá không hợp lệ.")
        prices[field] = value

    if (
        prices["min_price"] is not None
        and prices["max_price"] is not None
        and prices["min_price"] > prices["max_price"]
    ):
        abort(400, description="Giá thấp nhất không được lớn hơn giá cao nhất.")

    return {
        "search": search,
        "sort": sort,
        "min_price": prices["min_price"],
        "max_price": prices["max_price"],
        "category_id": category_id,
    }


@app.route("/search")
def search_products():
    filters = _catalog_filters()
    products = get_catalog_products(**filters)
    return _render("products/list.html", products=products, filters=filters)


@app.route("/<category_slug>")
def category_page(category_slug):
    categories_map = {record["slug"]: record for record in get_categories()}
    category = categories_map.get(category_slug)
    if category is None:
        abort(404)

    filters = _catalog_filters(category["category_id"])
    products = get_catalog_products(**filters)

    groups = {}
    for product in products:
        groups.setdefault(product["product_name"], []).append(product)
    return _render(
        "products/list.html", category_name=category["category_name"],
        groups=groups, products=products, filters=filters,
    )


@app.route("/products/<int:product_id>")
def product_detail(product_id):
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            f"""--sql
            SELECT p.*, {AVAILABLE_STOCK_SQL} AS available, c.category_name, c.slug, img.image_url
            FROM Products AS p
            JOIN Categories AS c ON c.category_id = p.category_id
            OUTER APPLY (
                SELECT TOP 1 pi.image_url
                FROM ProductImages AS pi
                WHERE pi.product_id = p.product_id
                ORDER BY pi.is_primary DESC, pi.image_id ASC
            ) AS img
            WHERE p.product_id = ? AND p.is_active = 1 AND c.is_active = 1;
            """,
            (product_id,),
        )
        products = rows_to_dicts(cursor)
        color_options = []
        rom_options = []
        if products:
            product = products[0]
            cursor.execute(
                f"""--sql
                SELECT product_id, color, ram, rom, charger_power, price,
                    {AVAILABLE_STOCK_SQL} AS stock_quantity, is_active
                FROM Products AS p
                WHERE category_id = ? AND is_active = 1
                    AND product_name = ?
                ORDER BY product_id ASC;
                """,
                (product["category_id"], product["product_name"]),
            )
            variants = rows_to_dicts(cursor)
            for variant in variants:
                if variant["rom"] and not any(
                    option["rom"] == variant["rom"] for option in rom_options
                ):
                    matching_variants = [
                        candidate
                        for candidate in variants
                        if candidate["rom"] == variant["rom"]
                        and candidate["ram"] == product["ram"]
                        and candidate["charger_power"] == product["charger_power"]
                    ]
                    matching_variant = next(
                        (
                            candidate
                            for candidate in matching_variants
                            if candidate["color"] == product["color"]
                            and candidate["is_active"]
                        ),
                        next(
                            (
                                candidate
                                for candidate in matching_variants
                                if candidate["is_active"]
                            ),
                            next(
                                (
                                    candidate
                                    for candidate in matching_variants
                                    if candidate["color"] == product["color"]
                                ),
                                matching_variants[0] if matching_variants else None,
                            ),
                        ),
                    )
                    if matching_variant:
                        rom_options.append(matching_variant)

            selected_variant_id = request.args.get("variant_id")
            if selected_variant_id is not None:
                try:
                    selected_variant_id = int(selected_variant_id)
                except ValueError:
                    abort(400, description="Phiên bản sản phẩm không hợp lệ.")
                if not any(
                    option["product_id"] == selected_variant_id
                    for option in rom_options
                ):
                    abort(404)
                cursor.execute(
                    f"""--sql
                    SELECT p.*, {AVAILABLE_STOCK_SQL} AS available, c.category_name, c.slug, img.image_url
                    FROM Products AS p
                    JOIN Categories AS c ON c.category_id = p.category_id
                    OUTER APPLY (
                        SELECT TOP 1 pi.image_url
                        FROM ProductImages AS pi
                        WHERE pi.product_id = p.product_id
                        ORDER BY pi.is_primary DESC, pi.image_id ASC
                    ) AS img
                    WHERE p.product_id = ?
                        AND p.category_id = ?
                        AND p.product_name = ? AND p.is_active = 1 AND c.is_active = 1;
                    """,
                    (
                        selected_variant_id,
                        product["category_id"],
                        product["product_name"],
                    ),
                )
                selected_products = rows_to_dicts(cursor)
                if not selected_products:
                    abort(404)
                product = selected_products[0]

            configurations = {}
            for variant in variants:
                configuration = (variant["ram"], variant["charger_power"])
                if configuration not in configurations or variant["product_id"] == product["product_id"]:
                    configurations[configuration] = variant
            for variant in variants:
                if variant["color"] and not any(
                    option["color"] == variant["color"] for option in color_options
                ):
                    matching_variant = next(
                        (
                            candidate
                            for candidate in variants
                            if candidate["color"] == variant["color"]
                            and candidate["rom"] == product["rom"]
                            and candidate["ram"] == product["ram"]
                            and candidate["charger_power"] == product["charger_power"]
                            and candidate["is_active"]
                        ),
                        None,
                    )
                    if matching_variant:
                        color_options.append(matching_variant)

    finally:
        conn.close()

    if not products:
        abort(404)

    return _render(
        "products/detail.html",
        product={**product, "stock_quantity": product["available"]},
        base_product_id=products[0]["product_id"],
        configurations=configurations,
        color_options=color_options,
        rom_options=rom_options,
        supports_engraving=(
            product["category_name"].casefold() in {"ipad", "airpods"}
            or "apple pencil" in product["product_name"].casefold()
        ),
    )

def _cart_items(cart):
    product_ids = [int(product_id) for product_id in cart]
    placeholders = ", ".join("?" for _ in product_ids)
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            f"""--sql
            SELECT p.product_id, p.product_name, p.color, p.price,
                {AVAILABLE_STOCK_SQL} AS stock_quantity, p.ram, p.rom, img.image_url
            FROM Products AS p
            OUTER APPLY (
                SELECT TOP 1 pi.image_url
                FROM ProductImages AS pi
                WHERE pi.product_id = p.product_id
                ORDER BY pi.is_primary DESC, pi.image_id ASC
            ) AS img
            WHERE p.product_id IN ({placeholders}) AND p.is_active = 1
                AND EXISTS (SELECT 1 FROM Categories c WHERE c.category_id = p.category_id AND c.is_active = 1);
            """,
            tuple(product_ids),
        )
        products = rows_to_dicts(cursor)
    finally:
        conn.close()

    items = []
    for product in products:
        product["quantity"] = cart.get(str(product["product_id"]), 0)
        product["line_total"] = product["price"] * product["quantity"]
        product["stock_available"] = product["quantity"] <= product["stock_quantity"]
        product["engraving_text"] = session.get("cart_engraving", {}).get(
            str(product["product_id"]), ""
        )
        items.append(product)

    return items


@app.route("/cart")
def cart_page():
    login_redirect = _require_customer_login(
        url_for("cart_page"),
        url_for("home"),
    )
    if login_redirect:
        return login_redirect

    cart = session.get("cart", {})
    if not cart:
        return _render("cart/index.html", items=[], total=0)

    items = _cart_items(cart)
    available_ids = {str(item["product_id"]) for item in items}
    unavailable = {key: cart[key] for key in cart if key not in available_ids}
    total = sum((item["line_total"] for item in items), 0)
    return _render(
        "cart/index.html", items=items, total=total, unavailable=unavailable,
        can_checkout=not unavailable and all(item["stock_available"] for item in items),
    )


@app.post("/cart/items/<int:product_id>")
def add_to_cart(product_id):
    login_redirect = _require_customer_login(
        url_for("product_detail", product_id=product_id),
        url_for("home"),
    )
    if login_redirect:
        return login_redirect

    quantity = request.form.get("quantity", type=int) if "quantity" in request.form else 1
    if quantity is None or quantity < 1:
        abort(400, description="Số lượng phải là số nguyên dương.")

    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            f"""--sql
            SELECT {AVAILABLE_STOCK_SQL} AS stock_quantity, p.product_name, c.category_name
            FROM Products AS p
            JOIN Categories AS c ON c.category_id = p.category_id
            WHERE p.product_id = ? AND p.is_active = 1 AND c.is_active = 1;
            """,
            (product_id,),
        )
        product = cursor.fetchone()
        if not product:
            abort(404)
    finally:
        conn.close()

    cart = session.get("cart", {})
    product_key = str(product_id)
    engraving_text = request.form.get("engraving_text", "").strip()
    supports_engraving = (
        product[2].casefold() in {"ipad", "airpods"}
        or "apple pencil" in product[1].casefold()
    )
    if engraving_text and (
        not supports_engraving
        or _nvarchar_length(engraving_text) > 30
        or any(ord(character) < 32 for character in engraving_text)
    ):
        abort(400, description="Nội dung khắc không hợp lệ hoặc sản phẩm không hỗ trợ khắc.")
    if product[0] < 1:
        return _flash_redirect("product_detail", "Sản phẩm hiện đã hết hàng.", "error", product_id=product_id)
    if cart.get(product_key, 0) + quantity > product[0]:
        return _flash_redirect("product_detail", "Số lượng vượt quá tồn kho hiện có.", "error", product_id=product_id)
    current_engraving = session.get("cart_engraving", {}).get(product_key, "")
    if cart.get(product_key, 0) and current_engraving != engraving_text:
        return _flash_redirect(
            "cart_page",
            "Mỗi cấu hình sản phẩm chỉ hỗ trợ một nội dung khắc trong mỗi đơn. "
            "Hãy xóa sản phẩm hiện tại trước khi chọn nội dung khác.",
            "error",
        )
    cart[product_key] = cart.get(product_key, 0) + quantity
    session["checkout_key"] = uuid4().hex
    session["cart"] = cart
    if engraving_text:
        engravings = session.get("cart_engraving", {})
        engravings[product_key] = engraving_text
        session["cart_engraving"] = engravings
    return _flash_redirect("cart_page", "Sản phẩm đã được thêm vào giỏ hàng")

@app.post("/cart/items/<int:product_id>/remove")
def remove_from_cart(product_id):
    login_redirect = _require_customer_login(
        url_for("cart_page"),
        url_for("home"),
    )
    if login_redirect:
        return login_redirect

    cart = session.get("cart", {})
    product_key = str(product_id)
    cart.pop(product_key, None)
    session["checkout_key"] = uuid4().hex
    session["cart"] = cart
    engravings = session.get("cart_engraving", {})
    engravings.pop(product_key, None)
    session["cart_engraving"] = engravings
    return redirect(url_for("cart_page"))


@app.post("/cart/items/<int:product_id>/quantity")
def update_cart_quantity(product_id):
    login_redirect = _require_customer_login(
        url_for("cart_page"),
        url_for("home"),
    )
    if login_redirect:
        return login_redirect

    try:
        quantity = int(request.form.get("quantity", ""))
    except ValueError:
        abort(400, description="Số lượng không hợp lệ.")
    if quantity < 1:
        abort(400, description="Số lượng phải lớn hơn 0.")

    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            f"""--sql
            SELECT {AVAILABLE_STOCK_SQL}
            FROM Products p JOIN Categories c ON c.category_id = p.category_id
            WHERE p.product_id = ? AND p.is_active = 1 AND c.is_active = 1;
            """,
            (product_id,),
        )
        product = cursor.fetchone()
    finally:
        conn.close()
    if not product:
        abort(404)
    if quantity > product[0]:
        return _flash_redirect("cart_page", "Số lượng vượt quá tồn kho hiện có.", "error")

    cart = session.get("cart", {})
    if str(product_id) not in cart:
        abort(404)
    cart[str(product_id)] = quantity
    session["checkout_key"] = uuid4().hex
    session["cart"] = cart
    return _flash_redirect("cart_page", "Đã cập nhật số lượng sản phẩm.")


@app.route("/checkout", methods=["GET", "POST"])
def checkout():
    login_redirect = _require_customer_login(
        url_for("checkout"),
        url_for("home"),
    )
    if login_redirect:
        return login_redirect

    cart = session.get("cart", {})
    if not cart:
        return _flash_redirect("cart_page", "Giỏ hàng của bạn đang trống.", "error")

    if request.method == "GET":
        items = _cart_items(cart)
        if len(items) != len(cart):
            return _flash_redirect("cart_page", "Một số sản phẩm trong giỏ không còn khả dụng.", "error")
        if any(item["quantity"] > item["stock_quantity"] for item in items):
            return _flash_redirect("cart_page", "Tồn kho không đủ cho số lượng đã chọn. Vui lòng cập nhật giỏ hàng.", "error")
        customer = _load_customer_profile()
        if customer is None:
            return _flash_redirect("login", "Vui lòng đăng nhập lại.", "error")
        # Old signed carts predate cart keys. Give concurrent first views the same key.
        if "checkout_key" not in session:
            session["checkout_key"] = hmac.digest(
                app.secret_key.encode(), f'{session["customer_user_id"]}/{_csrf_token()}'.encode(), "sha256"
            ).hex()[:32]
        checkout_key = session["checkout_key"]
        quote = order_receipt_serializer.dumps({
            "checkout_key": checkout_key,
            "prices": {str(item["product_id"]): str(item["price"]) for item in items},
        })
        return _render(
            "cart/checkout.html", quote=quote,
            items=items,
            total=sum((item["line_total"] for item in items), 0),
            payment_choices=PAYMENT_METHOD_LABELS.copy(),
            customer=customer,
        )

    shipping_address = request.form.get("shipping_address", "").strip()
    customer_note = request.form.get("note", "").strip()
    payment_choice = request.form.get("payment_method", "")
    installment_months = request.form.get("installment_months", "")
    payment_method, payment_error = _resolve_payment_method(payment_choice, installment_months)
    if payment_error:
        abort(400, description=payment_error)

    trade_in_requested = request.form.get("trade_in_requested") == "on"
    trade_in_device = request.form.get("trade_in_device", "").strip()
    consultation_requested = request.form.get("consultation_requested") == "on"
    consultation_message = request.form.get("consultation_message", "").strip()
    if (
        not shipping_address
        or _nvarchar_length(shipping_address) > 255
        or _nvarchar_length(customer_note) > 255
        or (trade_in_requested and not trade_in_device)
        or _nvarchar_length(trade_in_device) > 160
        or _nvarchar_length(consultation_message) > 255
    ):
        abort(400, description="Vui lòng nhập thông tin giao hàng hợp lệ.")

    try:
        quote = order_receipt_serializer.loads(request.form.get("quote", ""))
    except BadSignature:
        abort(400, description="Vui lòng mở lại trang đặt hàng để xác nhận giá.")
    key = session.get("checkout_key")
    if not key or quote.get("checkout_key") != key:
        return _flash_redirect("cart_page", "Giỏ hàng đã thay đổi. Vui lòng kiểm tra lại.", "error")

    product_ids = sorted(int(product_id) for product_id in cart)
    placeholders = ", ".join("?" for _ in product_ids)
    conn = get_connection()
    try:
        cursor = conn.cursor()
        # Serialize retries for this customer, including two simultaneous requests.
        cursor.execute(
            "SELECT user_id FROM Users WITH (UPDLOCK, ROWLOCK) "
            "WHERE user_id = ? AND role = 3 AND is_active = 1;", (session["customer_user_id"],)
        )
        if not cursor.fetchone():
            abort(403)
        cursor.execute(
            "SELECT order_id FROM Orders WHERE checkout_key = ? AND user_id = ?;",
            (key, session["customer_user_id"]),
        )
        previous = cursor.fetchone()
        if previous:
            conn.rollback()  # Release the customer lock on a replay.
            return _confirmed_order(previous[0])

        # Staff transitions take these same product locks in ascending order.
        for product_id in product_ids:
            cursor.execute(
                "SELECT product_id FROM Products WITH (UPDLOCK, ROWLOCK) WHERE product_id = ?;",
                (product_id,),
            )
            cursor.fetchone()
        cursor.execute(
            f"""--sql
            SELECT p.product_id, p.product_name, p.color, p.price,
                {AVAILABLE_STOCK_SQL} AS stock_quantity
            FROM Products AS p
            JOIN Categories AS c ON c.category_id = p.category_id
            WHERE p.product_id IN ({placeholders}) AND p.is_active = 1 AND c.is_active = 1;
            """, tuple(product_ids),
        )
        products = rows_to_dicts(cursor)
        products_by_id = {str(product["product_id"]): product for product in products}
        if len(products_by_id) != len(cart):
            abort(409, description="Một số sản phẩm không còn khả dụng.")
        if any(
            not 1 <= quantity <= products_by_id[product_id]["stock_quantity"]
            for product_id, quantity in cart.items()
        ):
            abort(409, description="Tồn kho không đủ cho số lượng đã chọn.")

        prices = {product_id: str(item["price"]) for product_id, item in products_by_id.items()}
        if quote["prices"] != prices:
            conn.rollback()
            return _flash_redirect("checkout", "Giá sản phẩm đã thay đổi. Vui lòng xác nhận tổng mới.", "error")

        items = [
            (
                products_by_id[product_id],
                quantity,
                session.get("cart_engraving", {}).get(product_id, ""),
            )
            for product_id, quantity in cart.items()
        ]
        total = sum(
            (product["price"] * quantity for product, quantity, _ in items),
            Decimal("0"),
        )
        if total > Decimal("9999999999999999.99"):
            abort(409, description="Tổng đơn hàng vượt giới hạn. Vui lòng giảm số lượng.")
        order_notes = []
        if customer_note:
            order_notes.append(f"Ghi chú khách hàng: {customer_note}")
        if trade_in_requested:
            order_notes.append(
                "Yêu cầu thẩm định thu cũ đổi mới (chưa trừ vào đơn hàng): "
                f"{trade_in_device}"
            )
        if consultation_requested:
            consultation_note = "Khách hàng yêu cầu tư vấn trực tuyến/gọi lại"
            if consultation_message:
                consultation_note += f": {consultation_message}"
            order_notes.append(consultation_note)
        note = "\n".join(order_notes) or None

        cursor.execute(
            """--sql
            UPDATE Users
            SET address = ?
            WHERE user_id = ? AND role = 3 AND is_active = 1;
            """,
            (
                shipping_address,
                session["customer_user_id"],
            ),
        )
        if cursor.rowcount != 1:
            abort(409, description="Tài khoản khách hàng không còn khả dụng.")

        cursor.execute(
            """--sql
            INSERT INTO Orders (
                user_id, total_amount, payment_method, shipping_address,
                shipping_fee, note, stock_committed, checkout_key
            )
            OUTPUT INSERTED.order_id
            VALUES (?, ?, ?, ?, 0, ?, 0, ?);
            """,
            (
                session["customer_user_id"],
                total,
                payment_method,
                shipping_address,
                note,
                key,
            ),
        )
        order_id = cursor.fetchone()[0]
        for product, quantity, engraving_text in items:
            cursor.execute(
                """--sql
                INSERT INTO OrderDetails (
                    order_id, product_id, quantity, unit_price, engraving_text
                )
                VALUES (?, ?, ?, ?, ?);
                """,
                (
                    order_id,
                    product["product_id"],
                    quantity,
                    product["price"],
                    engraving_text or None,
                ),
            )
        create_order_notification(
            cursor,
            session["customer_user_id"],
            order_id,
            "order_placed",
            "Đặt hàng thành công",
            f"Đơn hàng #{order_id} đã được tiếp nhận và đang chờ duyệt.",
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    return _confirmed_order(order_id)


def _confirmed_order(order_id):
    session.pop("cart", None)
    session.pop("cart_engraving", None)
    session.pop("checkout_key", None)
    receipt_token = order_receipt_serializer.dumps({"order_id": order_id})
    return _flash_redirect(
        "order_confirmation",
        "Đặt hàng thành công! Hóa đơn của bạn đã sẵn sàng để in.",
        order_id=order_id,
        receipt_token=receipt_token,
    )


@app.route("/orders/<int:order_id>/confirmation/<receipt_token>")
def order_confirmation(order_id, receipt_token):
    try:
        receipt_data = order_receipt_serializer.loads(receipt_token)
    except BadSignature:
        abort(404)
    if receipt_data.get("order_id") != order_id:
        abort(404)

    return _customer_order_detail(order_id, confirmation=True)


@app.get("/account/orders/<int:order_id>")
def customer_order_detail(order_id):
    return _customer_order_detail(order_id, confirmation=False)


def _customer_order_detail(order_id, confirmation):
    customer_id = session.get("customer_user_id")
    if customer_id is None:
        return redirect(url_for("login"))
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """--sql
            SELECT o.order_id, o.order_date, o.total_amount, o.payment_method,
                o.payment_status, o.shipping_address, o.shipping_fee,
                o.order_status, o.note, u.full_name, u.phone
            FROM Orders AS o
            JOIN Users AS u ON u.user_id = o.user_id
            WHERE o.order_id = ? AND o.user_id = ? AND u.role = 3 AND u.is_active = 1;
            """,
            (order_id, customer_id),
        )
        order_rows = rows_to_dicts(cursor)
        if not order_rows:
            abort(404)
        cursor.execute(
            """--sql
            SELECT p.product_name, p.color, d.quantity, d.unit_price,
                d.engraving_text, d.quantity * d.unit_price AS line_total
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

    return _render(
        "orders/confirmation.html",
        order=order_rows[0],
        items=items,
        home_url=url_for("home"),
        confirmation=confirmation,
    )

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        conn = get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute(
                """--sql
                SELECT user_id, full_name, password_hash, role, is_active
                FROM Users
                WHERE username = ?;
                """,
                (username,),
            )
            user = cursor.fetchone()
        finally:
            conn.close()

        if user and user[3] in (1, 2, 3) and user[4] and check_password_hash(user[2], password):
            if session.get("customer_user_id") not in (None, user[0]):
                session.pop("cart", None)
                session.pop("cart_engraving", None)
            _clear_auth_session()
            session.permanent = False

            next_url = request.args.get("next", "")
            safe_next_url = _is_safe_local_redirect(next_url)

            if user[3] == 3:
                session["customer_user_id"] = user[0]
                flash("Đăng nhập thành công. Bạn có thể tiếp tục mua sắm.", "success")
                session.pop("login_next", None)
                if safe_next_url and (
                    next_url in {url_for("cart_page"), url_for("checkout")}
                    or re.fullmatch(r"/products/\d+", next_url)
                ):
                    return redirect(next_url)
                return redirect(url_for("home"))

            session["admin_user_id" if user[3] == 1 else "sales_staff_id"] = user[0]
            if user[3] == 2:
                if safe_next_url and (next_url == "/staff" or next_url.startswith("/staff/")):
                    return redirect(next_url)
                return redirect(url_for("sales.dashboard"))
            if safe_next_url and (next_url == "/admin" or next_url.startswith("/admin/")):
                return redirect(next_url)
            return redirect(url_for("admin.dashboard"))

        flash(
            "Tên đăng nhập hoặc mật khẩu không hợp lệ, hoặc tài khoản chưa được kích hoạt.",
            "error",
        )

    return _form("auth/login.html")

@app.route("/forgot-password", methods=["GET", "POST"])
@app.route("/forgot_password", methods=["GET", "POST"])
def forgot_password():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        old_password = request.form.get("old_password", "")
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        if (
            not username
            or not old_password
            or len(password) < 8
            or password != confirm_password
        ):
            flash("Vui lòng kiểm tra lại thông tin đặt lại mật khẩu.", "error")
            return _form("auth/forgot_password.html")

        conn = get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute(
                """--sql
                SELECT user_id, password_hash
                FROM Users
                WHERE username = ? AND is_active = 1;
                """,
                (username,),
            )
            user = cursor.fetchone()
            if not user or not check_password_hash(user[1], old_password):
                flash("Tên đăng nhập hoặc mật khẩu cũ không đúng.", "error")
                return _form("auth/forgot_password.html")

            cursor.execute(
                """--sql
                UPDATE Users
                SET password_hash = ?
                WHERE user_id = ?;
                """,
                (generate_password_hash(password), user[0]),
            )
            if cursor.rowcount != 1:
                abort(409, description="Không thể đặt lại mật khẩu cho tài khoản này.")
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

        return _flash_redirect("login", "Mật khẩu của bạn đã được đặt lại thành công. Vui lòng đăng nhập lại.")

    return _form("auth/forgot_password.html")


@app.post("/logout")
def logout():
    session.pop("cart", None)
    session.pop("cart_engraving", None)
    _clear_auth_session()
    return _flash_redirect("login", "Bạn đã đăng xuất.")


def _load_customer_profile():
    customer_id = session.get("customer_user_id")
    if customer_id is None:
        return None

    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """--sql
            SELECT user_id, full_name, phone, email, address, username
            FROM Users
            WHERE user_id = ? AND role = 3 AND is_active = 1;
            """,
            (customer_id,),
        )
        row = cursor.fetchone()
    finally:
        conn.close()

    if not row:
        session.pop("cart", None)
        session.pop("cart_engraving", None)
        _clear_auth_session()
        return None

    return {
        "user_id": row[0],
        "full_name": row[1],
        "phone": row[2],
        "email": row[3],
        "address": row[4],
        "username": row[5],
    }


@app.get("/account")
def customer_account():
    customer = _load_customer_profile()
    if not customer:
        return _customer_required("Vui lòng đăng nhập để xem thông tin tài khoản.")

    return _render("account/profile.html", customer=customer)


@app.get("/account/orders")
def customer_orders():
    customer_id = _customer_id_required("Vui lòng đăng nhập để theo dõi đơn hàng.")
    if customer_id is None:
        return redirect(url_for("login"))

    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """--sql
            SELECT o.order_id, o.order_date, o.total_amount, o.order_status,
                o.payment_status, o.shipping_address, d.product_id,
                p.product_name, p.color, p.ram, p.rom, p.charger_power,
                d.quantity, d.unit_price, d.engraving_text,
                d.quantity * d.unit_price AS line_total
            FROM Orders AS o
            LEFT JOIN OrderDetails AS d ON d.order_id = o.order_id
            LEFT JOIN Products AS p ON p.product_id = d.product_id
            WHERE o.user_id = ?
            ORDER BY o.order_date DESC, o.order_id DESC, p.product_name ASC;
            """,
            (customer_id,),
        )
        order_rows = rows_to_dicts(cursor)
    finally:
        conn.close()

    orders_by_id = {}
    for row in order_rows:
        order = orders_by_id.setdefault(
            row["order_id"],
            {
                "order_id": row["order_id"],
                "order_date": row["order_date"],
                "total_amount": row["total_amount"],
                "order_status": row["order_status"],
                "payment_status": row["payment_status"],
                "shipping_address": row["shipping_address"],
                "items": [],
            },
        )
        if row["product_id"] is not None:
            order["items"].append(
                {
                    "product_name": row["product_name"],
                    "color": row["color"],
                    "ram": row["ram"],
                    "rom": row["rom"],
                    "charger_power": row["charger_power"],
                    "quantity": row["quantity"],
                    "unit_price": row["unit_price"],
                    "engraving_text": row["engraving_text"],
                    "line_total": row["line_total"],
                }
            )

    return _render("account/orders.html", orders=list(orders_by_id.values()))


@app.get("/account/notifications")
def customer_notifications():
    customer_id = _customer_id_required("Vui lòng đăng nhập để xem thông báo.")
    if customer_id is None:
        return redirect(url_for("login"))

    notifications = get_customer_notifications(customer_id)
    return _render("account/notifications.html", notifications=notifications)


@app.post("/account/notifications/read")
def mark_notifications_read():
    customer_id = _customer_id_required("Vui lòng đăng nhập để cập nhật thông báo.")
    if customer_id is None:
        return redirect(url_for("login"))

    mark_customer_notifications_read(customer_id)
    return redirect(url_for("customer_notifications"))


@app.post("/account/notifications/<int:notification_id>/delete")
def delete_customer_notification(notification_id):
    customer_id = _customer_id_required("Vui lòng đăng nhập để xóa thông báo.")
    if customer_id is None:
        return redirect(url_for("login"))

    if not delete_notification_record(customer_id, notification_id):
        abort(404)
    return _flash_redirect("customer_notifications", "Thông báo đã được xóa.")


@app.route("/account/edit", methods=["GET", "POST"])
def edit_customer_account():
    customer = _load_customer_profile()
    if not customer:
        return _customer_required("Vui lòng đăng nhập để chỉnh sửa tài khoản.")

    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        phone = request.form.get("phone", "").strip() or None
        email = request.form.get("email", "").strip() or None
        address = request.form.get("address", "").strip() or None
        customer.update(
            full_name=full_name,
            phone=phone,
            email=email,
            address=address,
        )

        if (
            not full_name
            or _nvarchar_length(full_name) > 100
            or (phone and not _validate_phone(phone))
            or (email and not _validate_email(email))
            or (address and _nvarchar_length(address) > 255)
        ):
            flash("Vui lòng kiểm tra lại thông tin cá nhân.", "error")
            return _render("account/edit.html", customer=customer)

        conn = get_connection()
        try:
            cursor = conn.cursor()
            if email:
                cursor.execute(
                    """--sql
                    SELECT user_id FROM Users
                    WHERE email = ? AND user_id <> ?;
                    """,
                    (email, customer["user_id"]),
                )
                if cursor.fetchone():
                    flash("Email này đã được sử dụng bởi tài khoản khác.", "error")
                    return _render("account/edit.html", customer=customer)

            cursor.execute(
                """--sql
                UPDATE Users
                SET full_name = ?, phone = ?, email = ?, address = ?
                WHERE user_id = ? AND role = 3 AND is_active = 1;
                """,
                (
                    full_name,
                    phone,
                    email,
                    address,
                    customer["user_id"],
                ),
            )
            if cursor.rowcount != 1:
                abort(409, description="Tài khoản khách hàng không còn khả dụng.")
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

        return _flash_redirect("customer_account", "Thông tin cá nhân đã được cập nhật.")

    return _render("account/edit.html", customer=customer)


@app.cli.command("create-admin")
def create_admin():
    """Create the first administrator account without exposing credentials in source."""
    username = click.prompt("Tên đăng nhập")
    full_name = click.prompt("Họ và tên")
    password = click.prompt(
        "Mật khẩu", hide_input=True, confirmation_prompt=True
    )
    if not username.strip() or not full_name.strip() or not password:
        raise click.ClickException("Tên đăng nhập, họ tên và mật khẩu không được để trống.")
    if len(password) < 8:
        raise click.ClickException("Mật khẩu phải có ít nhất 8 ký tự.")

    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT user_id FROM Users WHERE username = ?;", (username.strip(),))
        if cursor.fetchone():
            raise click.ClickException("Tên đăng nhập đã tồn tại.")

        cursor.execute(
            """--sql
            INSERT INTO Users (full_name, username, password_hash, role, is_active)
            VALUES (?, ?, ?, 1, 1);
            """,
            (
                full_name.strip(),
                username.strip(),
                generate_password_hash(password),
            ),
        )
        conn.commit()
    finally:
        conn.close()

    click.echo("Tài khoản quản trị đã được tạo.")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        phone = request.form.get("phone", "").strip()
        email = request.form.get("email", "").strip() or None
        address = request.form.get("address", "").strip() or None
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        errors = []
        if not full_name or _nvarchar_length(full_name) > 100:
            errors.append("Họ và tên phải có từ 1 đến 100 ký tự.")
        if not username or len(username) > 50:
            errors.append("Tên đăng nhập phải có từ 1 đến 50 ký tự.")
        if phone and not _validate_phone(phone):
            errors.append("Số điện thoại phải có từ 7 đến 15 chữ số.")
        if email and not _validate_email(email):
            errors.append("Địa chỉ email không hợp lệ.")
        if address and _nvarchar_length(address) > 255:
            errors.append("Địa chỉ tối đa 255 ký tự.")
        if len(password) < 8:
            errors.append("Mật khẩu cần ít nhất 8 ký tự.")
        if password != confirm_password:
            errors.append("Hai mật khẩu chưa khớp.")
        if errors:
            flash("Vui lòng kiểm tra lại thông tin đăng ký. " + " ".join(errors), "error")
            return _form("auth/register.html")

        conn = get_connection()
        try:
            cursor = conn.cursor()
            if email:
                cursor.execute(
                    """--sql
                    SELECT user_id FROM Users
                    WHERE username = ? OR email = ?;
                    """,
                    (username, email),
                )
            else:
                cursor.execute(
                    "SELECT user_id FROM Users WHERE username = ?;",
                    (username,),
                )
            if cursor.fetchone():
                flash("Tên đăng nhập hoặc email đã được sử dụng.", "error")
                return _form("auth/register.html")

            cursor.execute(
                """--sql
                INSERT INTO Users (
                    full_name, phone, email, address, username, password_hash,
                    role, is_active
                )
                VALUES (?, ?, ?, ?, ?, ?, 3, 1);
                """,
                (
                    full_name,
                    phone or None,
                    email,
                    address,
                    username,
                    generate_password_hash(password),
                ),
            )
            conn.commit()
        except pyodbc.IntegrityError as error:
            conn.rollback()
            if any(code in str(error) for code in ("2627", "2601")):
                flash("Tên đăng nhập hoặc email đã được sử dụng.", "error")
                return _form("auth/register.html")
            raise
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

        return _flash_redirect("login", "Đăng ký thành công. Vui lòng đăng nhập để tiếp tục.")

    return _form("auth/register.html")


@app.errorhandler(400)
@app.errorhandler(403)
@app.errorhandler(404)
@app.errorhandler(409)
def storefront_error(error):
    if request.blueprint in {"admin", "sales"}:
        return error
    messages = {
        400: "Dữ liệu chưa hợp lệ",
        403: "Truy cập bị từ chối",
        404: "Không tìm thấy trang",
        409: "Thông tin đã thay đổi",
    }
    description = {
        404: "Trang hoặc sản phẩm này không còn khả dụng.",
        403: "Tài khoản hiện tại không có quyền thực hiện thao tác này.",
    }.get(error.code, error.description)
    # An invalid request can fail before database access. Render its recovery links independently.
    return app.jinja_env.get_template("error.html").render(
        error=error, heading=messages[error.code], description=description, request=request
    ), error.code


if __name__ == "__main__":
    app.run()
