"""Run from the repository root with python -m tests.browser.phase3_browser (or see the Phase 3 guide)."""
import getpass
import json
import os
import subprocess
import threading
from contextlib import closing
from pathlib import Path

from werkzeug.serving import make_server, WSGIRequestHandler

from app import app
from database.connection import DATABASE, get_connection
from scripts.create_demo import ACCOUNTS


class QuietRequests(WSGIRequestHandler):
    def log_request(self, *args):
        pass


def run():
    if not (DATABASE or "").startswith("AppleStore_Demo_Final_"):
        raise ValueError("Chỉ chạy trên database demo Phase 3.")
    passwords = {name: os.getenv("PHASE3_" + name) or getpass.getpass(name + ": ") for name, _, _ in ACCOUNTS}
    with closing(get_connection()) as conn:
        assert conn.execute("SELECT DB_NAME()").fetchval() == DATABASE
        before, price = conn.execute("SELECT stock_quantity,price FROM Products WHERE product_id=6").fetchone()
        if before < 2:
            raise ValueError("Cần ít nhất hai sản phẩm ID 6 trong database demo.")
    server = make_server("127.0.0.1", 0, app, threaded=True, request_handler=QuietRequests)
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    try:
        payload = dict(base=f"http://127.0.0.1:{server.server_port}", passwords=passwords)
        result = subprocess.run(
            ["node", str(Path(__file__).with_name("phase3.cjs"))],
            input=json.dumps(payload), stdout=subprocess.PIPE, text=True, encoding="utf8",
            check=True, timeout=300,
        )
        summary = json.loads(result.stdout)
    finally:
        server.shutdown()
        thread.join()
        server.server_close()

    with closing(get_connection()) as conn:
        assert conn.execute("SELECT stock_quantity FROM Products WHERE product_id=6").fetchval() == before - 1
        for key, status, committed, last_event in [
            ("delivered", "Đã giao", True, "order_completed"), ("cancelled", "Đã hủy", False, "order_rejected")
        ]:
            order_id = summary[key]
            row = conn.execute("""
                SELECT o.order_status,o.stock_committed,o.payment_status,o.total_amount,
                       d.product_id,d.quantity,d.unit_price,u.username
                FROM Orders o JOIN OrderDetails d ON o.order_id=d.order_id JOIN Users u ON u.user_id=o.user_id
                WHERE o.order_id=?""", order_id).fetchall()
            assert [tuple(r) for r in row] == [(status, committed, "Chưa thanh toán", price, 6, 1, price, "demo_customer")]
            events = conn.execute("SELECT notification_type FROM CustomerNotifications WHERE order_id=? ORDER BY notification_id", order_id)
            assert [r[0] for r in events] == ["order_placed", "order_approved", last_event]
        assert summary["delta"] == price
    print(f"SQL + Chromium OK: {summary}; stock {before} -> {before-1}", flush=True)


if __name__ == "__main__":
    run()
