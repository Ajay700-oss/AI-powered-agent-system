"""
Unit tests for PurchaseOrderService (Feature C — PO Generation & Approval).

Tests use the existing SQLite database. No API keys, internet, or running
Ollama server required.
"""

import os
import sys
import unittest

# Add project root to path
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)

from tests.db_helper import (
    connect, insert_rfq, insert_purchase_order, insert_po_line,
    cleanup_test_records,
)
from services.purchase_order_service import PurchaseOrderService, VALID_TRANSITIONS


class TestPurchaseOrderService(unittest.TestCase):
    """Tests for PO creation, approval, sending, and completion."""

    def setUp(self):
        self.service = PurchaseOrderService()
        cleanup_test_records()

    def tearDown(self):
        cleanup_test_records()

    def _setup_rfq(self, rfq_id="RFQ-TEST-001"):
        """Insert a parent RFQ record so PO creation satisfies FK constraints."""
        insert_rfq(rfq_id, raw_message="Test RFQ", product="plywood",
                   qty=100.0, unit="sheet")

    def test_create_draft_po_single_line(self):
        """Creates a DRAFT PO with correct totals."""
        self._setup_rfq("RFQ-TEST-001")
        po_lines = [
            {"sku": "PLY-COM-18MM", "qty": 100.0, "unit_price": 1650.0,
             "total": 165000.0},
        ]
        po = self.service.create_draft_po(
            rfq_id="RFQ-TEST-001", supplier_id="S1", po_lines=po_lines
        )
        self.assertEqual(po["status"], "DRAFT")
        self.assertEqual(po["supplier_id"], "S1")
        self.assertEqual(po["rfq_id"], "RFQ-TEST-001")
        self.assertEqual(po["total_amount"], 165000.0)
        self.assertEqual(len(po["lines"]), 1)
        self.assertEqual(po["lines"][0]["sku"], "PLY-COM-18MM")
        self.assertEqual(po["lines"][0]["total"], 165000.0)
        self.assertIsNotNone(po["po_id"])
        self.assertIsNotNone(po["po_number"])

    def test_create_draft_po_multiple_lines(self):
        """Creates a DRAFT PO with multiple line items."""
        self._setup_rfq("RFQ-TEST-002")
        po_lines = [
            {"sku": "PLY-COM-18MM", "qty": 100.0, "unit_price": 1650.0,
             "total": 165000.0},
            {"sku": "HRD-HNG-4IN", "qty": 20.0, "unit_price": 45.0,
             "total": 900.0},
        ]
        po = self.service.create_draft_po(
            rfq_id="RFQ-TEST-002", supplier_id="S1", po_lines=po_lines
        )
        self.assertEqual(po["total_amount"], 165900.0)
        self.assertEqual(len(po["lines"]), 2)

    def test_create_pos_for_recommendation_single_supplier(self):
        """Creates one PO when all lines are from one supplier."""
        self._setup_rfq("RFQ-TEST-003")
        approved_lines = [
            {"supplier_id": "S1", "sku": "PLY-COM-18MM", "qty": 100.0,
             "unit_price": 1650.0, "total": 165000.0},
        ]
        pos = self.service.create_pos_for_recommendation(
            rfq_id="RFQ-TEST-003", approved_lines=approved_lines
        )
        self.assertEqual(len(pos), 1)
        self.assertEqual(pos[0]["supplier_id"], "S1")
        self.assertEqual(pos[0]["rfq_id"], "RFQ-TEST-003")

    def test_create_pos_for_recommendation_split_suppliers(self):
        """Creates separate POs for split orders, same rfq_id."""
        self._setup_rfq("RFQ-TEST-004")
        approved_lines = [
            {"supplier_id": "S1", "sku": "PLY-COM-18MM", "qty": 60.0,
             "unit_price": 1650.0, "total": 99000.0},
            {"supplier_id": "S3", "sku": "PLY-COM-18MM", "qty": 40.0,
             "unit_price": 1580.0, "total": 63200.0},
        ]
        pos = self.service.create_pos_for_recommendation(
            rfq_id="RFQ-TEST-004", approved_lines=approved_lines
        )
        self.assertEqual(len(pos), 2)
        # Both POs share the same rfq_id
        for po in pos:
            self.assertEqual(po["rfq_id"], "RFQ-TEST-004")
        supplier_ids = {po["supplier_id"] for po in pos}
        self.assertEqual(supplier_ids, {"S1", "S3"})

    def test_get_po_returns_full_details(self):
        """Retrieves a PO with all its line items."""
        self._setup_rfq("RFQ-TEST-005")
        po_lines = [
            {"sku": "STL-TMT-12MM", "qty": 500.0, "unit_price": 64.0,
             "total": 32000.0},
        ]
        created = self.service.create_draft_po(
            rfq_id="RFQ-TEST-005", supplier_id="S4", po_lines=po_lines
        )
        retrieved = self.service.get_po(created["po_id"])
        self.assertIsNotNone(retrieved)
        self.assertEqual(retrieved["po_id"], created["po_id"])
        self.assertEqual(retrieved["status"], "DRAFT")
        self.assertEqual(len(retrieved["lines"]), 1)
        self.assertEqual(retrieved["lines"][0]["sku"], "STL-TMT-12MM")

    def test_approve_po_changes_status_and_writes_price_history(self):
        """Approving a PO changes DRAFT→APPROVED and writes price_history."""
        self._setup_rfq("RFQ-TEST-006")
        po_lines = [
            {"sku": "PLY-COM-18MM", "qty": 100.0, "unit_price": 1650.0,
             "total": 165000.0},
        ]
        po = self.service.create_draft_po(
            rfq_id="RFQ-TEST-006", supplier_id="S1", po_lines=po_lines
        )
        self.assertEqual(po["status"], "DRAFT")

        approved = self.service.approve_po(po["po_id"])
        self.assertEqual(approved["status"], "APPROVED")

        # Verify price_history was written
        from services.price_memory import PriceMemoryService
        pms = PriceMemoryService()
        history = pms.get_last_purchase_price("S1", "PLY-COM-18MM")
        self.assertIsNotNone(history)
        self.assertEqual(float(history["unit_price"]), 1650.0)

    def test_send_po_after_approval(self):
        """SENT transition works after APPROVED."""
        self._setup_rfq("RFQ-TEST-007")
        po_lines = [
            {"sku": "FIN-VAR-1L", "qty": 10.0, "unit_price": 280.0,
             "total": 2800.0},
        ]
        po = self.service.create_draft_po(
            rfq_id="RFQ-TEST-007", supplier_id="S3", po_lines=po_lines
        )
        self.service.approve_po(po["po_id"])
        sent = self.service.send_po(po["po_id"])
        self.assertEqual(sent["status"], "SENT")

    def test_complete_po_after_send(self):
        """COMPLETED transition works after SENT (delivery received)."""
        self._setup_rfq("RFQ-TEST-008")
        po_lines = [
            {"sku": "PKG-CTN-5PLY", "qty": 500.0, "unit_price": 16.0,
             "total": 8000.0},
        ]
        po = self.service.create_draft_po(
            rfq_id="RFQ-TEST-008", supplier_id="S4", po_lines=po_lines
        )
        self.service.approve_po(po["po_id"])
        self.service.send_po(po["po_id"])
        completed = self.service.complete_po(po["po_id"])
        self.assertEqual(completed["status"], "COMPLETED")

    def test_invalid_transition_raises_error(self):
        """Cannot skip statuses (e.g., DRAFT→SENT)."""
        self._setup_rfq("RFQ-TEST-009")
        po_lines = [
            {"sku": "PLY-COM-18MM", "qty": 10.0, "unit_price": 1650.0,
             "total": 16500.0},
        ]
        po = self.service.create_draft_po(
            rfq_id="RFQ-TEST-009", supplier_id="S1", po_lines=po_lines
        )
        with self.assertRaises(ValueError):
            self.service.send_po(po["po_id"])  # DRAFT→SENT not allowed

    def test_delete_draft_po(self):
        """Can delete a DRAFT PO (manager cancellation)."""
        self._setup_rfq("RFQ-TEST-010")
        po_lines = [
            {"sku": "PLY-COM-18MM", "qty": 10.0, "unit_price": 1650.0,
             "total": 16500.0},
        ]
        po = self.service.create_draft_po(
            rfq_id="RFQ-TEST-010", supplier_id="S1", po_lines=po_lines
        )
        result = self.service.delete_draft_po(po["po_id"])
        self.assertTrue(result)
        # Verify it's gone
        retrieved = self.service.get_po(po["po_id"])
        self.assertIsNone(retrieved)

    def test_cannot_delete_approved_po(self):
        """Cannot delete a PO that has been approved."""
        self._setup_rfq("RFQ-TEST-011")
        po_lines = [
            {"sku": "PLY-COM-18MM", "qty": 10.0, "unit_price": 1650.0,
             "total": 16500.0},
        ]
        po = self.service.create_draft_po(
            rfq_id="RFQ-TEST-011", supplier_id="S1", po_lines=po_lines
        )
        self.service.approve_po(po["po_id"])
        with self.assertRaises(ValueError):
            self.service.delete_draft_po(po["po_id"])

    def test_get_pos_by_rfq(self):
        """Retrieves all POs for an RFQ."""
        self._setup_rfq("RFQ-SPLIT")
        self.service.create_draft_po(
            rfq_id="RFQ-SPLIT", supplier_id="S1",
            po_lines=[{"sku": "PLY-COM-18MM", "qty": 60.0,
                       "unit_price": 1650.0, "total": 99000.0}],
        )
        self.service.create_draft_po(
            rfq_id="RFQ-SPLIT", supplier_id="S3",
            po_lines=[{"sku": "PLY-COM-18MM", "qty": 40.0,
                       "unit_price": 1580.0, "total": 63200.0}],
        )
        pos = self.service.get_pos_by_rfq("RFQ-SPLIT")
        self.assertEqual(len(pos), 2)
        po_ids = {p["po_id"] for p in pos}
        self.assertEqual(len(po_ids), 2)


# Import PriceMemoryService here to avoid circular import issues
from services.price_memory import PriceMemoryService  # noqa: E402


if __name__ == "__main__":
    unittest.main()
