"""Create a new local demo catalog. Run with python -m scripts.create_demo."""
import getpass
import re
from contextlib import closing
from pathlib import Path
from uuid import uuid4

from werkzeug.security import generate_password_hash

from database.connection import get_connection

SQL_DIR = Path(__file__).resolve().parents[1] / "database" / "sql"
ACCOUNTS = (
    ("demo_admin", "Demo Quản trị", 1),
    ("demo_staff", "Demo Bán hàng", 2),
    ("demo_customer", "Demo Khách hàng", 3),
)
SCRIPTS = (
    "schema.sql", "homepage_products_setting_migration.sql", "purchasing_features_migration.sql",
    "customer_notifications_migration.sql", "storefront_checkout_migration.sql",
    "business_integrity_migration.sql", "seed.sql", "demo_stock.sql",
)


def create_demo(passwords):
    if any(len(passwords.get(name, "")) < 12 for name, _, _ in ACCOUNTS):
        raise ValueError("Mỗi mật khẩu demo cần ít nhất 12 ký tự.")
    name = "AppleStore_Demo_Final_" + uuid4().hex[:12]
    with closing(get_connection("master")) as admin:
        admin.autocommit = True
        admin.execute(f"CREATE DATABASE [{name}]")
    print(f"Database demo mới: {name}", flush=True)
    with closing(get_connection(name)) as conn:
        if conn.execute("SELECT DB_NAME()").fetchval() != name:
            raise RuntimeError("Sai database đích.")
        for filename in SCRIPTS:
            for batch in re.split(r"(?im)^GO\s*$", (SQL_DIR / filename).read_text("utf-8")):
                if batch.strip():
                    cursor = conn.execute(batch)
                    while cursor.nextset():
                        pass
        for username, label, role in ACCOUNTS:
            conn.execute(
                """INSERT INTO Users(username, full_name, password_hash, role, address)
                   VALUES (?, ?, ?, ?, ?)""",
                (username, label, generate_password_hash(passwords[username]), role, "Địa chỉ thử nghiệm"),
            )
        conn.commit()
    return name


if __name__ == "__main__":
    create_demo({username: getpass.getpass(f"Mật khẩu mới cho {username}: ") for username, _, _ in ACCOUNTS})
