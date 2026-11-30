"""
Test database helper for Phase 4 tests.

Provides functions to insert the necessary parent records (rfq, purchase_order,
po_line) so that foreign key constraints are satisfied when testing
price_history and purchase_order writes.
"""

import os
import sqlite3
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(PROJECT_ROOT, "data", "procurement.db")


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def insert_rfq(rfq_id: str, raw_message: str = "Test RFQ",
               product: str = "Test Product", qty: float = 100.0,
               unit: str = "sheet") -> None:
    """Insert an RFQ record (parent for purchase_order)."""
    with connect() as conn:
        conn.execute(
            """INSERT OR IGNORE INTO rfq
               (rfq_id, created_at, raw_message, product, qty, unit, grade,
                deadline, location, status)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'open')""",
            (
                rfq_id,
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                raw_message, product, qty, unit,
                None, None, None,
            ),
        )
        conn.commit()


def insert_purchase_order(
    po_id: str, rfq_id: str, supplier_id: str,
    po_number: Optional[str] = None, status: str = "DRAFT",
    total_amount: float = 0.0,
) -> None:
    """Insert a purchase_order record (parent for po_line)."""
    if po_number is None:
        po_number = f"PO-{uuid.uuid4().hex[:6].upper()}"
    with connect() as conn:
        conn.execute(
            """INSERT OR IGNORE INTO purchase_order
               (po_id, rfq_id, supplier_id, po_number, created_at, status,
                total_amount)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                po_id, rfq_id, supplier_id, po_number,
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                status, total_amount,
            ),
        )
        conn.commit()


def insert_po_line(
    po_line_id: int, po_id: str, sku: str,
    qty: float = 100.0, unit_price: float = 1650.0,
) -> None:
    """Insert a po_line record (parent for price_history)."""
    total = round(qty * unit_price, 2)
    with connect() as conn:
        conn.execute(
            """INSERT OR IGNORE INTO po_line
               (po_line_id, po_id, sku, qty, unit_price, total)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (po_line_id, po_id, sku, qty, unit_price, total),
        )
        conn.commit()


def insert_price_history(
    po_line_id: int, supplier_id: str, sku: str,
    qty: float, unit_price: float,
    purchase_date: Optional[str] = None,
) -> None:
    """Insert a price_history record directly (for testing reads)."""
    if purchase_date is None:
        purchase_date = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with connect() as conn:
        conn.execute(
            """INSERT OR IGNORE INTO price_history
               (po_line_id, supplier_id, sku, purchase_date, qty, unit_price)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (po_line_id, supplier_id, sku, purchase_date, qty, unit_price),
        )
        conn.commit()


def cleanup_test_records(test_prefix: str = "TEST") -> None:
    """Remove test-inserted records from tables (for test isolation)."""
    with connect() as conn:
        conn.execute(
            "DELETE FROM price_history WHERE po_line_id >= 90000"
        )
        conn.execute(
            "DELETE FROM po_line WHERE po_line_id >= 90000"
        )
        conn.execute(
            "DELETE FROM purchase_order WHERE po_id LIKE 'PO-TEST%' OR po_id LIKE 'PO-%' AND po_id NOT LIKE 'PO-%'"
        )
        conn.execute(
            "DELETE FROM rfq WHERE rfq_id LIKE 'RFQ-TEST%' OR rfq_id LIKE 'RFQ-%'"
        )
        conn.commit()
