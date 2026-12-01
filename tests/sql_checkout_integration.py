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
        self.database = "AppleStore_QA_" + uuid4().hex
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
