import re
import unittest
from datetime import datetime
from unittest.mock import patch

import app as store_app
from routes import sales as sales_routes


STAFF = (7, "Sales Staff", "SALESTAFF", 2, True)


class StaffUiCursor:
    listed_orders = []
    order_row = None
    order_items = []

    def __init__(self):
        self.row = None
        self.rows = []
        self.description = []
        self.rowcount = 1

    def execute(self, query, params=()):
        self.row = None
        self.rows = []
        self.description = []
        if "SELECT user_id, full_name, username, role, is_active" in query:
            if params[0] == STAFF[0]:
                self.row = STAFF
        elif "AS pending_orders" in query:
            self.description = [
                (name,)
                for name in ("pending_orders", "orders_today", "revenue_today", "revenue_month")
            ]
            self.rows = [(3, 5, 15000000, 42000000)]
        elif "SELECT TOP 8" in query:
            self.description = [
                (name,)
                for name in ("order_id", "full_name", "order_date", "total_amount", "order_status")
            ]
            self.rows = [
                (12, "Nguyen Van A", datetime(2026, 12, 1, 9, 15), 29990000, "Chờ duyệt"),
                (11, "Tran Thi B", datetime(2026, 12, 1, 8, 40), 19990000, "Đang giao"),
            ]
        elif "SELECT TOP 250" in query:
            self.description = [
                (name,)
                for name in (
                    "order_id",
                    "full_name",
                    "phone",
                    "order_date",
                    "total_amount",
                    "payment_method",
                    "shipping_address",
                    "order_status",
                )
            ]
            self.rows = list(self.listed_orders)
        elif "SELECT o.order_id, o.order_date" in query:
            self.description = [
                (name,)
                for name in (
                    "order_id",
                    "order_date",
                    "total_amount",
                    "payment_method",
                    "payment_status",
                    "shipping_address",
                    "shipping_fee",
                    "order_status",
                    "note",
                    "full_name",
                    "phone",
                    "email",
                )
            ]
            self.rows = [self.order_row] if self.order_row else []
        elif "SELECT p.product_name, p.color, d.quantity" in query:
            self.description = [
                ("product_name",),
                ("color",),
                ("quantity",),
                ("unit_price",),
                ("engraving_text",),
                ("line_total",),
            ]
            self.rows = list(self.order_items)
        elif "COUNT(*) AS order_count" in query:
            self.description = [("order_count",), ("revenue",)]
            self.rows = [(2, 49980000)]
        elif "AS quantity_sold" in query:
            self.description = [
                ("product_id",),
                ("product_name",),
                ("ram",),
                ("rom",),
                ("color",),
                ("charger_power",),
                ("quantity_sold",),
                ("revenue",),
            ]
            self.rows = []

    def fetchone(self):
        return self.row

    def fetchall(self):
        return self.rows


class StaffUiConnection:
    def cursor(self):
        return StaffUiCursor()

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        pass


class StaffUiTests(unittest.TestCase):
    def setUp(self):
        StaffUiCursor.listed_orders = [
            (12, "Nguyen Van A", "0901234567", datetime(2026, 12, 1, 9, 15), 29990000, "Thanh toán khi nhận hàng", "Q1, TP.HCM", "Chờ duyệt"),
            (11, "Tran Thi B", "0907654321", datetime(2026, 12, 1, 8, 40), 19990000, "Chuyển khoản ngân hàng", "Q3, TP.HCM", "Đang giao"),
            (10, "Le Van C", None, datetime(2026, 11, 30, 14, 0), 5490000, "Ví MoMo", "Ha Noi", "Đã giao"),
        ]
        StaffUiCursor.order_row = (
            12,
            datetime(2026, 12, 1, 9, 15),
            29990000,
            "Chuyển khoản ngân hàng",
            "Chưa thanh toán",
            "123 Nguyen Hue, Q1",
            0,
            "Chờ duyệt",
            "Khách yêu cầu gọi trước khi giao",
            "Nguyen Van A",
            "0901234567",
            "a@example.com",
        )
        StaffUiCursor.order_items = [
            ("iPad Pro M4", "Bạc", 1, 29990000, "For Minh", 29990000),
        ]
        store_app.app.config.update(TESTING=True, SECRET_KEY="staff-ui-test-secret")
        self.client = store_app.app.test_client()
        with self.client.session_transaction() as current_session:
            current_session["sales_staff_id"] = STAFF[0]
            current_session["csrf_token"] = "staff-ui-token"

        self.sales_conn_patch = patch.object(
            sales_routes, "get_connection", side_effect=StaffUiConnection
        )
        self.sales_conn_patch.start()
        self.addCleanup(self.sales_conn_patch.stop)

    def test_staff_layout_uses_dedicated_assets_and_accessible_shell(self):
        response = self.client.get("/staff/")
        html = response.get_data(as_text=True)

        self.assertEqual(response.status_code, 200)
        self.assertIn("css/staff.css", html)
        self.assertIn("js/staff.js", html)
        self.assertNotIn("css/admin.css", html)
        self.assertIn('href="#staff-main"', html)
        self.assertIn('aria-controls="staff-sidebar"', html)
        self.assertIn('aria-current="page"', html)
        self.assertIn('action="/logout"', html)
        self.assertIn('value="staff-ui-token"', html)

    def test_dashboard_highlights_pending_orders_and_real_stats(self):
        response = self.client.get("/staff/")
        html = response.get_data(as_text=True)

        self.assertEqual(response.status_code, 200)
        self.assertIn("stat-card-priority", html)
        self.assertIn("Duyệt ngay", html)
        self.assertIn("Chỉ đơn đã giao", html)
        self.assertIn("Nguyen Van A", html)
        self.assertIn("badge-pending", html)
        self.assertIn("badge-shipping", html)
        self.assertIn("/staff/orders/12/invoice", html)

    def test_orders_list_includes_client_filter_scope_note_and_transitions(self):
        response = self.client.get("/staff/orders")
        html = response.get_data(as_text=True)

        self.assertEqual(response.status_code, 200)
        self.assertIn("tối đa 250 đơn mới nhất", html)
        self.assertIn('data-filter-group="orders"', html)
        self.assertIn("badge-pending", html)
        self.assertIn("badge-shipping", html)
        self.assertIn("badge-completed", html)
        self.assertEqual(html.count('name="expected_status"'), 3)
        self.assertIn('name="expected_status" value="Chờ duyệt"', html)
        self.assertIn('name="expected_status" value="Đang giao"', html)
        # In-transit order exposes dropdown transitions from ORDER_STATUS_OPTIONS
        self.assertIn('<select name="order_status" aria-label="Trạng thái đơn 11">', html)
        # Ensure no nested forms
        self.assertIsNone(re.search(r"<form\b[^>]*>(?:(?!</form>).)*<form\b", html, re.S))

    def test_missing_expected_status_cannot_update_order(self):
        with patch.object(sales_routes, "update_order_status") as transition:
            response = self.client.post("/staff/orders/12/status", data={
                "csrf_token": "staff-ui-token", "order_status": "Đã hủy",
            })
        self.assertEqual(response.status_code, 400)
        transition.assert_not_called()

    def test_invoice_renders_order_detail_engraving_notes_and_print_control(self):
        response = self.client.get("/staff/orders/12/invoice")
        html = response.get_data(as_text=True)

        self.assertEqual(response.status_code, 200)
        self.assertIn("In / Lưu hóa đơn", html)
        self.assertIn("123 Nguyen Hue, Q1", html)
        self.assertIn("Chuyển khoản ngân hàng", html)
        self.assertIn("iPad Pro M4", html)
        self.assertIn("Khắc laser: For Minh", html)
        self.assertIn("Khách yêu cầu gọi trước khi giao", html)
        self.assertIn("a@example.com", html)

    def test_reports_include_quick_date_presets(self):
        response = self.client.get("/staff/reports?from_date=2026-12-01&to_date=2026-12-01")
        html = response.get_data(as_text=True)

        self.assertEqual(response.status_code, 200)
        self.assertIn("doanh số chỉ tính đơn đã giao", html)
        self.assertIn('data-date-preset="today"', html)
        self.assertIn('data-date-preset="7d"', html)
        self.assertIn('data-date-preset="month"', html)


if __name__ == "__main__":
    unittest.main()
