"""
Database access layer for the supplier catalogue.

Enforces supplier isolation: every query is filtered by supplier_id,
so a Supplier Agent can only read its own catalogue records.

All catalogue facts (price, stock, delivery, quality) are read from
SQLite and are treated as deterministic — LLMs must not override them.
"""

import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "procurement.db"


class CatalogueDB:
    """Read-only access to the supplier catalogue with isolation by supplier_id."""

    def __init__(self, db_path: str | None = None):
        self.db_path = db_path or str(DB_PATH)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def get_catalogue_for_supplier(self, supplier_id: str) -> List[Dict[str, Any]]:
        """Return all catalogue entries for the given supplier.

        Isolation: only rows where supplier_id matches are returned.
        Uses a parameterized query — no SQL injection risk.
        """
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM catalogue WHERE supplier_id = ?",
                (supplier_id,),
            ).fetchall()
            return [dict(row) for row in rows]

    def get_product(self, supplier_id: str, sku: str) -> Optional[Dict[str, Any]]:
        """Return a single product for the given supplier, or None if not found."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM catalogue WHERE supplier_id = ? AND sku = ?",
                (supplier_id, sku),
            ).fetchone()
            return dict(row) if row else None

    def get_supplier_info(self, supplier_id: str) -> Optional[Dict[str, Any]]:
        """Return supplier master data (name, location, reliability, etc.)."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM suppliers WHERE supplier_id = ?",
                (supplier_id,),
            ).fetchone()
            return dict(row) if row else None

    def validate_product_price(self, supplier_id: str, sku: str, claimed_price: float) -> bool:
        """Check that a claimed price matches the catalogue exactly."""
        product = self.get_product(supplier_id, sku)
        if product is None:
            return False
        return abs(float(product["price"]) - float(claimed_price)) < 0.01

    def validate_product_stock(self, supplier_id: str, sku: str, claimed_stock: float) -> bool:
        """Check that a claimed stock quantity matches the catalogue exactly."""
        product = self.get_product(supplier_id, sku)
        if product is None:
            return False
        return abs(float(product["stock_qty"]) - float(claimed_stock)) < 0.01

    def get_products_by_category(self, category_id: int) -> List[Dict[str, Any]]:
        """Return all catalogue entries in a category (across all suppliers).

        Used by the Main Agent for category routing — not by supplier agents.
        """
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM catalogue WHERE category_id = ?",
                (category_id,),
            ).fetchall()
            return [dict(row) for row in rows]
