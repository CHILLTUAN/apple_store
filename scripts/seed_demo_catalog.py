"""Seed an explicitly named AppleStore_Demo_* database from the repository."""
import argparse
import hashlib
import json
import re
from contextlib import closing
from pathlib import Path

from database.connection import get_connection


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "data" / "demo_catalog" / "catalog.json"


def read_catalog():
    models = json.loads(MANIFEST.read_text(encoding="utf-8"))
    static = (ROOT / "static").resolve()
    keys = set()
    for model in models:
        path = (static / model["image"]).resolve(strict=True)
        if not path.is_relative_to(static) or hashlib.sha256(path.read_bytes()).hexdigest() != model["sha256"]:
            raise ValueError(f"Invalid catalog image: {model['image']}")
        for variant in model["variants"]:
            key = (model["category"], model["name"], variant["color"], variant["ram"],
                   variant["rom"], variant.get("charger_power"))
            if key in keys or variant["price"] <= 0 or variant["stock"] < 0:
                raise ValueError(f"Invalid or duplicate variant: {key}")
            keys.add(key)
    return models


def add_variant(cursor, category, model, variant):
    """Return counts of inserted products and images. Preserve existing SKU data."""
    attributes = [variant.get(key) for key in ("color", "ram", "rom", "charger_power")]
    existing = cursor.execute(
        """SELECT product_id FROM Products WITH (UPDLOCK, HOLDLOCK)
           WHERE category_id=? AND product_name=? AND ISNULL(color,'')=?
           AND ISNULL(ram,'')=? AND ISNULL(rom,'')=? AND ISNULL(charger_power,'')=?""",
        category, model["name"], *(value or "" for value in attributes),
    ).fetchall()
    if len(existing) > 1:
        raise ValueError(f"Duplicate database SKU for {model['name']}")
    if existing:
        product_id = existing[0][0]
        images = cursor.execute(
            "SELECT image_url FROM ProductImages WHERE product_id=?", product_id,
        ).fetchall()
        if any(row[0] == model["image"] for row in images):
            return 0, 0
        if images:
            raise ValueError(f"Conflicting image for existing product {product_id}")
    else:
        product_id = cursor.execute(
            """INSERT INTO Products(category_id,product_name,color,ram,rom,charger_power,
                      price,stock_quantity,description,is_active)
               OUTPUT inserted.product_id VALUES(?,?,?,?,?,?,?,?,?,1)""",
            category, model["name"], *attributes, variant["price"], variant["stock"],
            model["description"],
        ).fetchval()
    cursor.execute(
        "INSERT INTO ProductImages(product_id,image_url,is_primary) VALUES(?,?,1)",
        product_id, model["image"],
    )
    return int(not existing), 1


def seed(database):
    if len(database) > 128 or not re.fullmatch(r"AppleStore_Demo_[A-Za-z0-9_]+", database):
        raise ValueError("Specify an AppleStore_Demo_* database using letters, digits or underscores.")
    models = read_catalog()
    products = images = 0
    with closing(get_connection(database)) as connection:
        connection.autocommit = False
        with connection:  # pyodbc commits the whole batch on success and rolls back on error.
            cursor = connection.cursor()
            if cursor.execute("SELECT DB_NAME()").fetchval() != database:
                raise RuntimeError("Connected database does not match --database.")
            cursor.execute("SET TRANSACTION ISOLATION LEVEL SERIALIZABLE")
            categories = dict(cursor.execute(
                "SELECT slug,category_id FROM Categories WHERE is_active=1"
            ).fetchall())
            for model in models:
                for variant in model["variants"]:
                    new_products, new_images = add_variant(cursor, categories[model["category"]], model, variant)
                    products += new_products
                    images += new_images
    return products, images


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", required=True)
    args = parser.parse_args()
    products, images = seed(args.database)
    print(f"{args.database}: {products} Products, {images} ProductImages inserted.")
