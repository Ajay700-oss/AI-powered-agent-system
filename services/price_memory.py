"""
Price Memory Service for the AI Procurement Agent.

Feature A — Price Memory (AGENTS.md Sections 7-8).

Responsibilities:
- Retrieve confirmed purchase prices from price_history.
- Compare current supplier quotations against previous confirmed prices.
- Show price differences and percentage changes.
- Write confirmed purchase prices to price_history ONLY after PO approval
  and confirmation (never at quote time).

All price history data comes from SQLite. The LLM never invents prices.
"""

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "procurement.db"


class PriceMemoryService:
    """Manages price memory: historical confirmed purchases vs current quotes."""

    def __init__(self, db_path: str | None = None):
        self.db_path = db_path or str(DB_PATH)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def get_last_purchase_price(
        self, supplier_id: str, sku: str
    ) -> Optional[Dict[str, Any]]:
        """Get the most recent confirmed purchase price for a SKU from a supplier.

        Only reads from price_history (confirmed purchases), never from
        quotation_history (quotes are not purchases).

        Returns a dict with purchase_date, unit_price, qty, or None if no
        history exists.
        """
        with self._connect() as conn:
            row = conn.execute(
                """SELECT supplier_id, sku, purchase_date, unit_price, qty, po_line_id
                   FROM price_history
                   WHERE supplier_id = ? AND sku = ?
                   ORDER BY purchase_date DESC, id DESC
                   LIMIT 1""",
                (supplier_id, sku),
            ).fetchone()
            return dict(row) if row else None

    def get_price_history(
        self, supplier_id: str, sku: str, limit: int = 5
    ) -> List[Dict[str, Any]]:
        """Get the last N confirmed purchase prices for a SKU from a supplier."""
        with self._connect() as conn:
            rows = conn.execute(
                """SELECT purchase_date, unit_price, qty, po_line_id
                   FROM price_history
                   WHERE supplier_id = ? AND sku = ?
                   ORDER BY purchase_date DESC, id DESC
                   LIMIT ?""",
                (supplier_id, sku, limit),
            ).fetchall()
            return [dict(row) for row in rows]

    def compare_quote_to_history(
        self, current_price: float, supplier_id: str, sku: str
    ) -> Dict[str, Any]:
        """Compare a current quotation against previous confirmed purchase prices.

        Returns a dict with:
          - has_history: bool
          - last_price: float or None
          - delta: float or None (current - last)
          - delta_percent: float or None
          - price_trend: "increased" | "decreased" | "same" | "no_history"
          - history: list of recent purchases

        Never writes to price_history here — only reads.
        """
        history = self.get_price_history(supplier_id, sku, limit=5)
        last = self.get_last_purchase_price(supplier_id, sku)

        result: Dict[str, Any] = {
            "has_history": False,
            "last_price": None,
            "delta": None,
            "delta_percent": None,
            "price_trend": "no_history",
            "history": history,
        }

        if last is None:
            return result

        last_price = float(last["unit_price"])
        result["has_history"] = True
        result["last_price"] = last_price

        delta = current_price - last_price
        result["delta"] = round(delta, 2)

        if last_price > 0:
            delta_percent = (delta / last_price) * 100
            result["delta_percent"] = round(delta_percent, 2)

        if abs(delta) < 0.01:
            result["price_trend"] = "same"
        elif delta > 0:
            result["price_trend"] = "increased"
        else:
            result["price_trend"] = "decreased"

        return result

    def record_confirmed_purchase(
        self,
        po_line_id: int,
        supplier_id: str,
        sku: str,
        qty: float,
        unit_price: float,
    ) -> int:
        """Write a confirmed purchase price to price_history.

        CALLED ONLY AFTER:
        1. Manager approves the purchase.
        2. Purchase Order is confirmed (status APPROVED or SENT).

        NOT called when a supplier submits a quote — quotations go to
        quotation_history, not price_history.

        Args:
            po_line_id: The PO line item this purchase corresponds to.
            supplier_id: Supplier who was purchased from.
            sku: Product SKU purchased.
            qty: Quantity purchased.
            unit_price: Confirmed purchase price per unit (INR).

        Returns:
            The id of the inserted price_history row.
        """
        with self._connect() as conn:
            cursor = conn.execute(
                """INSERT INTO price_history
                   (po_line_id, supplier_id, sku, purchase_date, qty, unit_price)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    po_line_id,
                    supplier_id,
                    sku,
                    datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    qty,
                    unit_price,
                ),
            )
            conn.commit()
            return cursor.lastrowid
