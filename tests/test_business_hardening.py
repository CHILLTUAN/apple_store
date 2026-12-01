import unittest
from io import BytesIO
from unittest.mock import patch

from werkzeug.datastructures import FileStorage

import app as store
from database.order_repository import OrderPermissionError, OrderStatusTransitionError, update_order_status
from routes import admin, sales
from test_order_inventory import InventoryCursor


class BusinessValidationTests(unittest.TestCase):
    def test_product_numbers_and_strings_fit_database(self):
        form = dict(product_name="Mac", stock_quantity="2", category_id="1", price="10.50")
        for field, invalid in (
            ("price", "-1"), ("price", "NaN"), ("price", "0.001"), ("price", "1e99"),
            ("stock_quantity", "-1"), ("stock_quantity", "2147483648"),
            ("stock_quantity", "2.5"), ("category_id", "0"),
            ("rom", "x" * 21), ("color", "🟢" * 26), ("product_name", ""),
            ("image_url", "../outside.png"),
        ):
            with self.subTest(field=field, invalid=invalid), self.assertRaises(ValueError):
                admin._product_form_data({**form, field: invalid})
        self.assertEqual(admin._product_form_data(form)[5], 2)

    def test_user_edit_uses_create_limits(self):
        valid = ("Linh", "linh", "linh@example.com", "0912345678", "Hà Nội")
        self.assertTrue(admin._valid_user_fields(*valid))
        for index, value in enumerate(("x" * 101, "x" * 51, "invalid", "123", "x" * 256)):
            fields = list(valid)
            fields[index] = value
            self.assertFalse(admin._valid_user_fields(*fields))

    def test_media_type_checked_before_any_file_write(self):
        upload = FileStorage(stream=BytesIO(b"not an image"), filename="image.jpg")
        with self.assertRaises(ValueError):
            admin._save_uploaded_image(upload, "products", "sản phẩm")

    def test_invalid_slug_rejected_before_database_write(self):
        for slug in ("cart", "admin", "mixed/slash", "a" * 101):
            with self.subTest(slug=slug), self.assertRaises(ValueError):
                admin._save_category(None, None, "Danh mục", slug, 1, None)

    def test_transition_checks_actor_before_order_access(self):
        cursor = InventoryCursor()
        with self.assertRaises(OrderPermissionError):
            update_order_status(cursor, 1, "Đã hủy", actor_id=3)
        self.assertEqual((cursor.stock, cursor.status, cursor.notifications), (5, "Chờ duyệt", []))

    def test_stale_rejection_does_not_cancel_approved_order(self):
        cursor = InventoryCursor(status="Đang chuẩn bị", stock_committed=True)
        with self.assertRaises(OrderStatusTransitionError):
            update_order_status(cursor, 1, "Đã hủy", actor_id=2, expected_status="Chờ duyệt")
        self.assertEqual((cursor.stock, cursor.status, cursor.notifications), (5, "Đang chuẩn bị", []))

    def test_customer_post_cannot_enter_either_operator_blueprint(self):
        client = store.app.test_client()
        with client.session_transaction() as session:
            session.update(customer_user_id=2, csrf_token="qa")
        with patch.object(admin, "get_connection", side_effect=AssertionError), patch.object(
            sales, "get_connection", side_effect=AssertionError
        ):
            for url in ("/admin/users/1/delete", "/staff/orders/1/status"):
                res = client.post(url, data={"csrf_token": "qa", "role": 1})
                self.assertEqual(res.status_code, 302)
                self.assertTrue(res.location.startswith("/login"))

    def test_external_and_malformed_redirects_are_rejected(self):
        for target in ("https://example.org", "//example.org", "/\\example.org", "/\r\npage"):
            self.assertFalse(store._is_safe_local_redirect(target))

    def test_state_machine_rejects_skips_and_reopening_terminal_orders(self):
        for before, after in (
            ("Chờ duyệt", "Đã giao"), ("Chờ duyệt", "Đang giao"),
            ("Đã giao", "Đang chuẩn bị"), ("Đã hủy", "Chờ duyệt"),
            ("Đang giao", "Đang chuẩn bị"), ("khác", "khác"),
        ):
            cursor = InventoryCursor(status=before)
            with self.subTest(before=before, after=after), self.assertRaises(OrderStatusTransitionError):
                update_order_status(cursor, 1, after, actor_id=2)
            self.assertEqual((cursor.stock, cursor.status, cursor.notifications), (5, before, []))
