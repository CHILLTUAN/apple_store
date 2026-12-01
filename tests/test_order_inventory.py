import unittest

from database.order_repository import (
    OrderStatusTransitionError,
    update_order_status,
)


class InventoryCursor:
    def __init__(self, status="Chờ duyệt", stock_committed=False, stock=5):
        self.status = status
        self.stock_committed = stock_committed
        self.stock = stock
        self.row = None
        self.rows = []
        self.rowcount = 0
        self.notifications = []

    def execute(self, query, params=()):
        self.row = None
        self.rows = []
        self.rowcount = 0
        if "SELECT user_id FROM Users WITH" in query:
            self.row = (2,) if params == (2,) else None
        elif "SELECT product_id FROM OrderDetails" in query:
            self.rows = [(10,)]
        elif "SELECT product_id FROM Products WITH" in query:
            self.row = (10,)
        elif "SELECT order_status, stock_committed" in query:
            self.row = (self.status, self.stock_committed, 42)
        elif "INSERT INTO CustomerNotifications" in query:
            self.notifications.append(params)
        elif "SELECT product_id, quantity FROM OrderDetails" in query:
            self.rows = [(10, 2)]
        elif "SET stock_quantity = stock_quantity - ?" in query:
            quantity = params[0]
            if self.stock >= quantity:
                self.stock -= quantity
                self.rowcount = 1
        elif "SET stock_quantity = stock_quantity + ?" in query:
            self.stock += params[0]
            self.rowcount = 1
        elif "SET order_status = N'Đã hủy'" in query:
            self.status = "Đã hủy"
            self.stock_committed = False
        elif "SET order_status = ?, stock_committed = 1" in query:
            self.status = params[0]
            self.stock_committed = True
        elif "UPDATE Orders SET order_status = ?" in query:
            self.status = params[0]

    def fetchone(self):
        return self.row

    def fetchall(self):
        return self.rows


class OrderInventoryTests(unittest.TestCase):
    def test_approval_deducts_stock_and_cancellation_restores_it(self):
        cursor = InventoryCursor()
        update_order_status(cursor, 1, "Đang chuẩn bị", actor_id=2)
        self.assertEqual(cursor.stock, 3)
        self.assertTrue(cursor.stock_committed)
        self.assertEqual(cursor.notifications[0][2], "order_approved")

        update_order_status(cursor, 1, "Đã hủy", actor_id=2)
        self.assertEqual(cursor.stock, 5)
        self.assertFalse(cursor.stock_committed)
        self.assertEqual(cursor.notifications[1][2], "order_rejected")

    def test_cancelling_pending_order_releases_reservation_without_stock_change(self):
        cursor = InventoryCursor()
        update_order_status(cursor, 1, "Đã hủy", actor_id=2)
        self.assertEqual(cursor.stock, 5)
        self.assertFalse(cursor.stock_committed)
        self.assertIn("không được duyệt", cursor.notifications[0][4])

    def test_completing_preparing_order_notifies_customer(self):
        cursor = InventoryCursor()
        update_order_status(cursor, 1, "Đang chuẩn bị", actor_id=2)

        update_order_status(cursor, 1, "Đã giao", actor_id=2)

        self.assertEqual(cursor.status, "Đã giao")
        self.assertEqual(cursor.notifications[1][2], "order_completed")
        self.assertIn("hoàn tất", cursor.notifications[1][4])

    def test_completing_in_transit_order_notifies_customer(self):
        cursor = InventoryCursor(status="Đang giao", stock_committed=True)

        update_order_status(cursor, 1, "Đã giao", actor_id=2)

        self.assertEqual(cursor.status, "Đã giao")
        self.assertEqual(cursor.notifications[0][2], "order_completed")

    def test_completed_order_cannot_be_cancelled_or_deleted(self):
        cursor = InventoryCursor(status="Đã giao", stock_committed=True)

        with self.assertRaises(OrderStatusTransitionError):
            update_order_status(cursor, 1, "Đã hủy", actor_id=2)

        self.assertEqual(cursor.status, "Đã giao")
        self.assertTrue(cursor.stock_committed)
        self.assertEqual(cursor.stock, 5)
        self.assertEqual(cursor.notifications, [])

    def test_approval_fails_without_enough_stock(self):
        cursor = InventoryCursor(stock=1)
        with self.assertRaises(OrderStatusTransitionError):
            update_order_status(cursor, 1, "Đang chuẩn bị", actor_id=2)
        self.assertEqual(cursor.status, "Chờ duyệt")


if __name__ == "__main__":
    unittest.main()
