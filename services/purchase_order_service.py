"""
Purchase Order Service for the AI Procurement Agent.

Feature C — Manager Approval and Purchase Order Generation (AGENTS.md
Sections 10-11).

Responsibilities:
- Create Purchase Orders only after manager approval.
- Single-supplier purchase → one PO; split purchase → separate PO per supplier.
- All POs from the same request share the same rfq_id.
- PO statuses: DRAFT → APPROVED → SENT → COMPLETED (delivery tracked separately).
- Write confirmed purchase prices to price_history immediately after PO
  confirmation (NOT at quote time, NOT on delivery).

No automatic purchasing or payment. Manager makes the final decision.
"""

import sqlite3
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from services.price_memory import PriceMemoryService

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "procurement.db"

# Valid PO status transitions
VALID_TRANSITIONS: Dict[str, List[str]] = {
    "DRAFT": ["APPROVED"],
    "APPROVED": ["SENT"],
    "SENT": ["COMPLETED"],
    "COMPLETED": [],
}


class PurchaseOrderService:
    """Manages Purchase Order creation, approval, and status transitions."""

    def __init__(self, db_path: str | None = None):
        self.db_path = db_path or str(DB_PATH)
        self.price_memory = PriceMemoryService(db_path)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def create_draft_po(
        self,
        rfq_id: str,
        supplier_id: str,
        po_lines: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """Create a DRAFT Purchase Order for a single supplier.

        Does NOT write to price_history — that happens only after approval.

        Args:
            rfq_id: The RFQ this PO belongs to.
            supplier_id: The supplier being ordered from.
            po_lines: List of dicts with sku, qty, unit_price, total.

        Returns:
            A dict with po_id, po_number, status, total_amount, and lines.
        """
        po_id = f"PO-{uuid.uuid4().hex[:8].upper()}"
        po_number = f"PO-{uuid.uuid4().hex[:6].upper()}"

        total_amount = 0.0
        lines_for_insert: List[Dict[str, Any]] = []

        for line in po_lines:
            sku = line["sku"]
            qty = float(line["qty"])
            unit_price = float(line["unit_price"])
            line_total = round(qty * unit_price, 2)
            total_amount += line_total
            lines_for_insert.append(
                {
                    "sku": sku,
                    "qty": qty,
                    "unit_price": unit_price,
                    "total": line_total,
                }
            )

        with self._connect() as conn:
            conn.execute(
                """INSERT INTO purchase_order
                   (po_id, rfq_id, supplier_id, po_number, created_at,
                    status, total_amount)
                   VALUES (?, ?, ?, ?, ?, 'DRAFT', ?)""",
                (
                    po_id,
                    rfq_id,
                    supplier_id,
                    po_number,
                    datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    round(total_amount, 2),
                ),
            )
            for line in lines_for_insert:
                conn.execute(
                    """INSERT INTO po_line
                       (po_id, sku, qty, unit_price, total)
                       VALUES (?, ?, ?, ?, ?)""",
                    (
                        po_id,
                        line["sku"],
                        line["qty"],
                        line["unit_price"],
                        line["total"],
                    ),
                )
            conn.commit()

        return {
            "po_id": po_id,
            "po_number": po_number,
            "rfq_id": rfq_id,
            "supplier_id": supplier_id,
            "status": "DRAFT",
            "total_amount": round(total_amount, 2),
            "lines": lines_for_insert,
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }

    def create_pos_for_recommendation(
        self,
        rfq_id: str,
        approved_lines: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        """Create one PO per supplier from an approved recommendation.

        Groups approved line items by supplier and creates a separate PO
        for each supplier. All POs share the same rfq_id.

        Args:
            rfq_id: The RFQ this purchase belongs to.
            approved_lines: List of dicts with supplier_id, sku, qty,
                unit_price, total.

        Returns:
            A list of PO dicts (one per supplier).
        """
        # Group lines by supplier
        by_supplier: Dict[str, List[Dict[str, Any]]] = {}
        for line in approved_lines:
            sid = line["supplier_id"]
            if sid not in by_supplier:
                by_supplier[sid] = []
            by_supplier[sid].append(line)

        pos: List[Dict[str, Any]] = []
        for sid, lines in by_supplier.items():
            po = self.create_draft_po(rfq_id, sid, lines)
            pos.append(po)

        return pos

    def get_po(self, po_id: str) -> Optional[Dict[str, Any]]:
        """Retrieve a Purchase Order by ID, including its line items."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM purchase_order WHERE po_id = ?", (po_id,)
            ).fetchone()
            if not row:
                return None

            po = dict(row)
            lines = conn.execute(
                "SELECT * FROM po_line WHERE po_id = ?", (po_id,)
            ).fetchall()
            po["lines"] = [dict(l) for l in lines]
            return po

    def get_pos_by_rfq(self, rfq_id: str) -> List[Dict[str, Any]]:
        """Retrieve all Purchase Orders for a given RFQ."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM purchase_order WHERE rfq_id = ? ORDER BY created_at",
                (rfq_id,),
            ).fetchall()
            pos = []
            for row in rows:
                po = dict(row)
                lines = conn.execute(
                    "SELECT * FROM po_line WHERE po_id = ?", (po["po_id"],)
                ).fetchall()
                po["lines"] = [dict(l) for l in lines]
                pos.append(po)
            return pos

    def _validate_transition(self, current_status: str, new_status: str) -> None:
        """Validate that a PO status transition is allowed."""
        allowed = VALID_TRANSITIONS.get(current_status, [])
        if new_status not in allowed:
            raise ValueError(
                f"Invalid PO status transition: {current_status} → {new_status}. "
                f"Allowed: {allowed}"
            )

    def approve_po(self, po_id: str) -> Dict[str, Any]:
        """Approve a DRAFT Purchase Order.

        Changes status DRAFT → APPROVED and writes confirmed purchase prices
        to price_history immediately (AGENTS.md Section 8).

        This is the point at which price_history is updated — NOT on delivery
        completion.

        Args:
            po_id: The PO to approve.

        Returns:
            The updated PO dict.
        """
        po = self.get_po(po_id)
        if not po:
            raise ValueError(f"Purchase Order {po_id} not found.")

        self._validate_transition(po["status"], "APPROVED")

        # Update PO status in its own connection, then close it
        # before writing to price_history (avoids SQLite database lock
        # from concurrent connections).
        with self._connect() as conn:
            conn.execute(
                "UPDATE purchase_order SET status = 'APPROVED' WHERE po_id = ?",
                (po_id,),
            )
            conn.commit()

        # Write confirmed purchase prices to price_history (AGENTS.md §8)
        # Each call opens and closes its own connection.
        for line in po["lines"]:
            self.price_memory.record_confirmed_purchase(
                po_line_id=line["po_line_id"],
                supplier_id=po["supplier_id"],
                sku=line["sku"],
                qty=line["qty"],
                unit_price=line["unit_price"],
            )

        return self.get_po(po_id)

    def send_po(self, po_id: str) -> Dict[str, Any]:
        """Mark an APPROVED PO as SENT to the supplier.

        Args:
            po_id: The PO to send.

        Returns:
            The updated PO dict.
        """
        po = self.get_po(po_id)
        if not po:
            raise ValueError(f"Purchase Order {po_id} not found.")

        self._validate_transition(po["status"], "SENT")

        with self._connect() as conn:
            conn.execute(
                "UPDATE purchase_order SET status = 'SENT' WHERE po_id = ?",
                (po_id,),
            )
            conn.commit()

        return self.get_po(po_id)

    def complete_po(self, po_id: str) -> Dict[str, Any]:
        """Mark a SENT PO as COMPLETED (delivery received).

        This tracks delivery completion separately from price_history.
        price_history was already written at approval time.

        Args:
            po_id: The PO to mark complete.

        Returns:
            The updated PO dict.
        """
        po = self.get_po(po_id)
        if not po:
            raise ValueError(f"Purchase Order {po_id} not found.")

        self._validate_transition(po["status"], "COMPLETED")

        with self._connect() as conn:
            conn.execute(
                "UPDATE purchase_order SET status = 'COMPLETED' WHERE po_id = ?",
                (po_id,),
            )
            conn.commit()

        return self.get_po(po_id)

    def reject_po(self, po_id: str) -> Dict[str, Any]:
        """Reject a DRAFT Purchase Order.

        Sets status back to DRAFT (manager can revise) — actually, since
        there's no REJECTED status in AGENTS.md, we just leave it as DRAFT
        and let the manager create a new PO if needed.

        Actually, AGENTS.md says statuses are DRAFT → APPROVED → SENT →
        COMPLETED. There's no REJECTED. So rejecting means the PO stays
        DRAFT and is not acted upon.

        Args:
            po_id: The PO to reject.

        Returns:
            The PO dict (unchanged, still DRAFT).
        """
        po = self.get_po(po_id)
        if not po:
            raise ValueError(f"Purchase Order {po_id} not found.")

        if po["status"] != "DRAFT":
            raise ValueError(
                f"Cannot reject PO in status {po['status']}. Only DRAFT POs can be rejected."
            )

        return po

    def delete_draft_po(self, po_id: str) -> bool:
        """Delete a DRAFT Purchase Order (manager cancelled it).

        Only DRAFT POs can be deleted. APPROVED/SENT/COMPLETED POs cannot
        be deleted once confirmed.

        Args:
            po_id: The PO to delete.

        Returns:
            True if deleted, False if not found.
        """
        po = self.get_po(po_id)
        if not po:
            return False

        if po["status"] != "DRAFT":
            raise ValueError(
                f"Cannot delete PO in status {po['status']}. Only DRAFT POs can be deleted."
            )

        with self._connect() as conn:
            conn.execute("DELETE FROM po_line WHERE po_id = ?", (po_id,))
            conn.execute("DELETE FROM purchase_order WHERE po_id = ?", (po_id,))
            conn.commit()

        return True
