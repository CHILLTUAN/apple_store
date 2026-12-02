"""Explicit SQL Server integration suite. Creates and removes its own database."""

import re
import unittest
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from pathlib import Path
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

import pyodbc

import app as store
from database import connection


class CheckoutQuote(HTMLParser):
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "input" and attrs.get("name") == "quote":
            self.value = attrs["value"]


class SqlCheckoutTests(unittest.TestCase):
    def setUp(self):
        # A unique catalog per test isolates inventory, triggers and customer records.
        # Release every ODBC connection before removing this temporary database.
        self.enterContext(patch.object(pyodbc, "pooling", False))
        self.database = "AppleStore_Demo_QA_" + uuid4().hex
        with patch.object(connection, "DATABASE", "master"):
            admin = connection.get_connection()
        admin.autocommit = True
        self.addCleanup(admin.close)
        admin.execute(f"CREATE DATABASE [{self.database}]")
        self.addCleanup(admin.execute, f"DROP DATABASE [{self.database}]")
        self.enterContext(patch.object(connection, "DATABASE", self.database))

        conn = connection.get_connection()
        try:
            self.assertEqual(conn.execute("SELECT DB_NAME()").fetchval(), self.database)
            sql_dir = Path(__file__).resolve().parents[1] / "database" / "sql"
            for filename in ("schema.sql", "seed.sql"):
                for batch in re.split(r"(?im)^GO\s*$", (sql_dir / filename).read_text("utf-8")):
                    if batch.strip():
                        cursor = conn.execute(batch)
                        while cursor.nextset():
                            pass
            conn.execute("UPDATE Products SET stock_quantity = 1 WHERE product_id = 2")
            conn.execute("""
                INSERT INTO Users (username, full_name, address, password_hash)
                VALUES ('first', 'QA', 'original', 'unused'), ('second', 'QA', 'original', 'unused')
            """)
            conn.commit()
        finally:
            conn.close()

    def review(self, user_id, key):
        client = store.app.test_client()
        with client.session_transaction() as session:
            session.update(customer_user_id=user_id, cart={"2": 1}, checkout_key=key, csrf_token="qa")
        page = client.get("/checkout")
        self.assertEqual(page.status_code, 200)
        parser = CheckoutQuote()
        parser.feed(page.get_data(as_text=True))
        return client, dict(quote=parser.value, csrf_token="qa", shipping_address="updated", payment_method="cod")

    def submit_together(self, reviews):
        barrier = Barrier(2)

        def submit(review):
            client, form = review
            barrier.wait(timeout=10)
            return client.post("/checkout", data=form)

        with ThreadPoolExecutor(max_workers=2) as pool:
            return list(pool.map(submit, reviews))

    def counts(self):
        conn = connection.get_connection()
        try:
            return tuple(conn.execute("""
                SELECT (SELECT COUNT(*) FROM Orders), (SELECT COUNT(*) FROM OrderDetails),
                    (SELECT COUNT(*) FROM CustomerNotifications),
                    (SELECT COUNT(*) FROM Users WHERE address='updated'),
                    (SELECT stock_quantity FROM Products WHERE product_id=2)
            """).fetchone())
        finally:
            conn.close()

    def test_simultaneous_retry_returns_the_same_receipt(self):
        key = uuid4().hex
        first, second = self.submit_together([self.review(1, key), self.review(1, key)])
        self.assertEqual((first.status_code, second.status_code), (302, 302))
        self.assertEqual(first.location, second.location)
        self.assertIn("/confirmation/", first.location)
        self.assertEqual(self.counts(), (1, 1, 1, 1, 1))

    def test_only_one_customer_can_reserve_the_last_unit(self):
        responses = self.submit_together([self.review(user, uuid4().hex) for user in (1, 2)])
        self.assertEqual(sorted(r.status_code for r in responses), [302, 409])
        self.assertEqual(self.counts(), (1, 1, 1, 1, 1))

    def test_notification_failure_rolls_back_the_entire_order(self):
        client, form = self.review(1, uuid4().hex)
        conn = connection.get_connection()
        try:
            conn.execute("""
                CREATE TRIGGER QA_reject_notification ON CustomerNotifications AFTER INSERT AS
                BEGIN
                    THROW 51000, 'QA notification failure', 1;
                END
            """)
            conn.commit()
        finally:
            conn.close()
        with patch.dict(store.app.config, TESTING=True):
            with self.assertRaises(pyodbc.Error):
                client.post("/checkout", data=form)
        self.assertEqual(self.counts(), (0, 0, 0, 0, 1))
        with client.session_transaction() as session:
            self.assertEqual(session["cart"], {"2": 1})

    def operator(self, role=2):
        conn = connection.get_connection()
        try:
            user_id = conn.execute(
                "INSERT INTO Users(username, full_name, password_hash, role) "
                "OUTPUT INSERTED.user_id VALUES (?, 'QA operator', 'unused', ?)",
                (uuid4().hex, role),
            ).fetchval()
            conn.commit()
        finally:
            conn.close()
        return self.operator_client(user_id, role)

    def operator_client(self, user_id, role):
        client = store.app.test_client()
        with client.session_transaction() as session:
            session["sales_staff_id" if role == 2 else "admin_user_id"] = user_id
            session["csrf_token"] = "qa"
        return client

    def placed_order(self):
        client, form = self.review(1, uuid4().hex)
        receipt = client.post("/checkout", data=form)
        self.assertEqual(receipt.status_code, 302)
        return int(receipt.location.split("/")[2])

    def submit_status(self, client, order_id, status, expected):
        response = client.post(f"/staff/orders/{order_id}/status", data={
            "csrf_token": "qa", "order_status": status, "expected_status": expected,
        })
        self.assertEqual(response.status_code, 302)

    def test_two_staff_approve_and_cancel_exactly_once(self):
        order_id = self.placed_order()
        operators = [self.operator(), self.operator()]
        for status, expected, totals in [
            ("Đang chuẩn bị", "Chờ duyệt", (1, 1, 2, 1, 0)),
            ("Đã hủy", "Đang chuẩn bị", (1, 1, 3, 1, 1)),
        ]:
            barrier = Barrier(2)

            def submit(client):
                barrier.wait(timeout=10)
                self.submit_status(client, order_id, status, expected)

            with ThreadPoolExecutor(max_workers=2) as pool:
                list(pool.map(submit, operators))
            self.assertEqual(self.counts(), totals)
        conn = connection.get_connection()
        try:
            row = conn.execute("SELECT order_status, stock_committed, payment_status FROM Orders").fetchone()
            self.assertEqual(tuple(row), ("Đã hủy", False, "Chưa thanh toán"))
            events = conn.execute("SELECT notification_type FROM CustomerNotifications ORDER BY notification_id").fetchall()
            self.assertEqual([r[0] for r in events], ["order_placed", "order_approved", "order_rejected"])
        finally:
            conn.close()

    def test_reservation_floor_and_stale_editor_cannot_overwrite_approval(self):
        order_id = self.placed_order()
        staff = self.operator()
        conn = connection.get_connection()
        try:
            cur = conn.execute("SELECT category_id, product_name, price, color, ram, rom, charger_power FROM Products WHERE product_id=2")
            fields = dict(zip([col[0] for col in cur.description], cur.fetchone()))
        finally:
            conn.close()
        fields.update(original_stock="1", stock_quantity="0", csrf_token="qa")
        response = staff.post("/staff/products/2/edit", data=fields)
        self.assertIn("thấp hơn".encode(), response.data)
        self.assertEqual(self.counts()[-1], 1)
        self.submit_status(staff, order_id, "Đang chuẩn bị", "Chờ duyệt")
        fields["stock_quantity"] = "1"
        response = staff.post("/staff/products/2/edit", data=fields)
        self.assertIn("Tồn kho đã thay đổi".encode(), response.data)
        self.assertEqual(self.counts()[-1], 0)
        fields["original_stock"] = "0"
        self.assertEqual(staff.post("/staff/products/2/edit", data=fields).status_code, 302)
        self.assertEqual(self.counts()[-1], 1)

    def test_revoked_staff_and_bad_csrf_cannot_commit_changes(self):
        order_id = self.placed_order()
        staff = self.operator()
        path = f"/staff/orders/{order_id}/status"
        for token in ("", "sai✓"):
            response = staff.post(path, data={"order_status": "Đã hủy", "csrf_token": token})
            self.assertEqual(response.status_code, 400)
        conn = connection.get_connection()
        try:
            conn.execute("UPDATE Users SET is_active=0 WHERE role=2")
            conn.commit()
        finally:
            conn.close()
        response = staff.post(path, data={"order_status": "Đã hủy", "csrf_token": "qa"})
        self.assertTrue(response.location.endswith("/login"))
        self.assertEqual(self.counts(), (1, 1, 1, 1, 1))

    def test_status_notification_failure_rolls_back_stock_and_status(self):
        order_id = self.placed_order()
        staff = self.operator()
        conn = connection.get_connection()
        try:
            conn.execute("""
                CREATE TRIGGER QA_reject_status_event ON CustomerNotifications AFTER INSERT AS
                BEGIN
                    THROW 51003, 'QA status notification failure', 1;
                END
            """)
            conn.commit()
            with patch.dict(store.app.config, TESTING=True), self.assertRaises(pyodbc.Error):
                self.submit_status(staff, order_id, "Đang chuẩn bị", "Chờ duyệt")
            self.assertEqual(conn.execute("SELECT order_status FROM Orders").fetchval(), "Chờ duyệt")
            self.assertEqual(self.counts(), (1, 1, 1, 1, 1))
        finally:
            conn.close()

    def test_reports_recognize_delivered_sales_at_invoiced_prices(self):
        from routes import admin, sales
        from flask import render_template

        staff = self.operator()
        manager = self.operator(1)
        order_id = self.placed_order()
        conn = connection.get_connection()
        try:
            amount = conn.execute("SELECT total_amount FROM Orders WHERE order_id=?", order_id).fetchval()
            conn.execute("UPDATE Products SET price=1 WHERE product_id=2")
            for status in ("Đã hủy", "Đang giao", "Đang chuẩn bị"):
                conn.execute("""INSERT INTO Orders(user_id,total_amount,shipping_address,order_status)
                                VALUES (1,1234,'QA',?)""", status)
            conn.commit()
        finally:
            conn.close()

        for delivered in (False, True):
            if delivered:
                self.submit_status(staff, order_id, "Đang chuẩn bị", "Chờ duyệt")
                self.submit_status(staff, order_id, "Đã giao", "Đang chuẩn bị")
            expected = amount if delivered else 0
            with patch.object(sales, "render_template", wraps=render_template) as render:
                self.assertEqual(staff.get("/staff/reports").status_code, 200)
                ctx = render.call_args.kwargs
                self.assertEqual(ctx["totals"]["revenue"], expected)
                self.assertEqual(sum(row["revenue"] for row in ctx["product_sales"]), expected)
            with patch.object(admin, "render_template", wraps=render_template) as render:
                self.assertEqual(manager.get("/admin/revenue").status_code, 200)
                ctx = render.call_args.kwargs
                self.assertEqual(sum(row["revenue"] for row in ctx["monthly_sales"]), expected)
                self.assertEqual(sum(row["revenue"] for row in ctx["product_sales"]), expected)
            for client, path, module in [(staff, "/staff/", sales), (manager, "/admin/", admin)]:
                with patch.object(module, "render_template", wraps=render_template) as render:
                    self.assertEqual(client.get(path).status_code, 200)
                    self.assertEqual(render.call_args.kwargs["stats"]["revenue_today"], expected)

    def test_additive_migration_on_phase_one_schema(self):
        conn = connection.get_connection()
        try:
            for table, constraint in [("OrderDetails", "quantity"), ("OrderDetails", "price"),
                                      ("Products", "price"), ("Products", "stock")]:
                conn.execute(f"ALTER TABLE {table} DROP CONSTRAINT CK_{table}_{constraint}")
            conn.commit()
            migration = (Path(__file__).resolve().parents[1] / "database/sql/business_integrity_migration.sql").read_text("utf-8")
            for _ in range(2):
                conn.execute(migration)
                conn.commit()
            with self.assertRaises(pyodbc.IntegrityError):
                conn.execute("UPDATE Products SET stock_quantity=-1 WHERE product_id=2")
            conn.rollback()
            self.assertEqual(self.counts()[-1], 1)
        finally:
            conn.close()

    def test_demo_stock_seed_repeats_before_first_order_only(self):
        script = (Path(__file__).resolve().parents[1] / "database/sql/demo_stock.sql").read_text("utf-8")
        conn = connection.get_connection()
        try:
            for _ in range(2):
                conn.execute(script)
                conn.commit()
            self.assertEqual(conn.execute(
                "SELECT COUNT(*) FROM Products WHERE product_id IN (2,6,8) AND stock_quantity=5"
            ).fetchval(), 3)
            conn.commit()
            self.placed_order()
            with self.assertRaises(pyodbc.Error):
                conn.execute(script)
            conn.rollback()
            self.assertEqual(self.counts(), (1, 1, 1, 1, 5))
        finally:
            conn.close()

    def test_customer_cannot_read_receipt_or_delete_another_customers_notice(self):
        owner, form = self.review(1, uuid4().hex)
        receipt = owner.post("/checkout", data=form).location
        order_id = int(receipt.split("/")[2])
        conn = connection.get_connection()
        try:
            n_id = conn.execute("SELECT notification_id FROM CustomerNotifications").fetchval()
        finally:
            conn.close()
        other = store.app.test_client()
        with other.session_transaction() as session:
            session.update(customer_user_id=2, csrf_token="qa")
        for path in (receipt, f"/account/orders/{order_id}"):
            self.assertEqual(owner.get(path).status_code, 200)
            self.assertEqual(other.get(path).status_code, 404)
        self.assertEqual(other.post(
            f"/account/notifications/{n_id}/delete", data={"csrf_token": "qa"}
        ).status_code, 404)
        self.assertEqual(self.counts()[2], 1)

    def test_admin_delete_keeps_cancelled_guest_history(self):
        order_id = self.placed_order()
        self.submit_status(self.operator(), order_id, "Đã hủy", "Chờ duyệt")
        conn = connection.get_connection()
        try:
            conn.execute("UPDATE Users SET username='guest_historical' WHERE user_id=1")
            conn.commit()
            response = self.operator(1).post("/admin/users/1/delete", data={"csrf_token": "qa"})
            self.assertEqual(response.status_code, 302)
            self.assertEqual(self.counts(), (1, 1, 2, 1, 1))
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM Users WHERE user_id=1").fetchval(), 1)
        finally:
            conn.close()
