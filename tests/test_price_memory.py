"""
Unit tests for PriceMemoryService (Feature A — Price Memory).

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
    insert_price_history, cleanup_test_records,
)
from services.price_memory import PriceMemoryService


class TestPriceMemory(unittest.TestCase):
    """Tests for price history retrieval and comparison."""

    def setUp(self):
        self.service = PriceMemoryService()
        cleanup_test_records()

    def tearDown(self):
        cleanup_test_records()

    def _setup_purchase_chain(self, po_line_id=99991, supplier_id="S1",
                              sku="PLY-COM-18MM", qty=50.0, unit_price=1650.0):
        """Create the full chain: rfq → purchase_order → po_line → price_history."""
        rfq_id = f"RFQ-TEST-{po_line_id}"
        po_id = f"PO-TEST-{po_line_id}"
        insert_rfq(rfq_id, raw_message="Test RFQ", product="plywood",
                   qty=qty, unit="sheet")
        insert_purchase_order(po_id, rfq_id, supplier_id,
                              po_number=f"PO-TEST-{po_line_id}",
                              status="APPROVED", total_amount=qty * unit_price)
        insert_po_line(po_line_id, po_id, sku, qty, unit_price)
        insert_price_history(po_line_id, supplier_id, sku, qty, unit_price)
        return rfq_id, po_id, po_line_id

    def test_get_last_purchase_price_no_history(self):
        """Returns None when no purchase history exists for a SKU/supplier."""
        result = self.service.get_last_purchase_price("S1", "NONEXISTENT-SKU")
        self.assertIsNone(result)

    def test_record_and_retrieve_purchase_price(self):
        """Records a confirmed purchase and retrieves it correctly."""
        rfq_id = "RFQ-TEST-RETRIEVE"
        po_id = "PO-TEST-RETRIEVE"
        insert_rfq(rfq_id, raw_message="Test", product="plywood",
                   qty=100.0, unit="sheet")
        insert_purchase_order(po_id, rfq_id, "S1",
                              po_number="PO-RETRIEVE",
                              status="APPROVED", total_amount=160000.0)
        insert_po_line(99999, po_id, "PLY-COM-18MM", 100.0, 1600.0)

        # Record the purchase through the service (simulates PO approval)
        self.service.record_confirmed_purchase(
            po_line_id=99999, supplier_id="S1", sku="PLY-COM-18MM",
            qty=100.0, unit_price=1600.0,
        )

        result = self.service.get_last_purchase_price("S1", "PLY-COM-18MM")
        self.assertIsNotNone(result)
        self.assertEqual(result["supplier_id"], "S1")
        self.assertEqual(result["sku"], "PLY-COM-18MM")
        self.assertEqual(float(result["unit_price"]), 1600.0)
        self.assertEqual(float(result["qty"]), 100.0)

    def test_get_price_history_returns_multiple(self):
        """Returns multiple historical purchases ordered by date desc."""
        rfq_id = "RFQ-TEST-HIST"
        po_id = "PO-TEST-HIST"
        insert_rfq(rfq_id, raw_message="Test", product="steel",
                   qty=500.0, unit="kg")
        insert_purchase_order(po_id, rfq_id, "S2",
                              po_number="PO-HIST",
                              status="APPROVED", total_amount=64000.0)
        insert_po_line(99998, po_id, "STL-TMT-12MM", 500.0, 64.0)
        insert_po_line(99997, po_id, "STL-TMT-12MM", 1000.0, 60.0)

        # Insert two price_history records manually (since record_confirmed_purchase
        # needs valid po_line_ids)
        with connect() as conn:
            conn.execute(
                """INSERT INTO price_history
                   (po_line_id, supplier_id, sku, purchase_date, qty, unit_price)
                   VALUES (?, ?, ?, ?, ?, ?),
                          (?, ?, ?, ?, ?, ?)""",
                (
                    99998, "S2", "STL-TMT-12MM",
                    "2026-01-01 10:00:00", 500.0, 64.0,
                    99997, "S2", "STL-TMT-12MM",
                    "2026-01-02 10:00:00", 1000.0, 60.0,
                ),
            )
            conn.commit()

        history = self.service.get_price_history("S2", "STL-TMT-12MM", limit=5)
        self.assertEqual(len(history), 2)
        # Most recent first (2026-01-02 > 2026-01-01)
        self.assertEqual(float(history[0]["unit_price"]), 60.0)
        self.assertEqual(float(history[1]["unit_price"]), 64.0)

    def test_compare_quote_to_history_no_history(self):
        """Returns no_history when there is no previous purchase."""
        result = self.service.compare_quote_to_history(
            current_price=1650.0, supplier_id="S1", sku="NONEXISTENT-SKU"
        )
        self.assertFalse(result["has_history"])
        self.assertEqual(result["price_trend"], "no_history")
        self.assertIsNone(result["last_price"])

    def test_compare_quote_to_history_price_increased(self):
        """Detects price increase vs historical price."""
        self._setup_purchase_chain(
            po_line_id=99996, supplier_id="S1", sku="PLY-COM-18MM",
            qty=100.0, unit_price=1500.0,
        )
        result = self.service.compare_quote_to_history(
            current_price=1650.0, supplier_id="S1", sku="PLY-COM-18MM"
        )
        self.assertTrue(result["has_history"])
        self.assertEqual(result["last_price"], 1500.0)
        self.assertEqual(result["delta"], 150.0)
        self.assertEqual(result["price_trend"], "increased")
        self.assertEqual(result["delta_percent"], 10.0)

    def test_compare_quote_to_history_price_decreased(self):
        """Detects price decrease vs historical price."""
        self._setup_purchase_chain(
            po_line_id=99995, supplier_id="S4", sku="STL-TMT-12MM",
            qty=1000.0, unit_price=70.0,
        )
        result = self.service.compare_quote_to_history(
            current_price=64.0, supplier_id="S4", sku="STL-TMT-12MM"
        )
        self.assertTrue(result["has_history"])
        self.assertEqual(result["price_trend"], "decreased")
        self.assertEqual(result["delta"], -6.0)

    def test_compare_quote_to_history_same_price(self):
        """Detects same price vs historical price."""
        self._setup_purchase_chain(
            po_line_id=99994, supplier_id="S3", sku="FIN-VAR-1L",
            qty=10.0, unit_price=280.0,
        )
        result = self.service.compare_quote_to_history(
            current_price=280.0, supplier_id="S3", sku="FIN-VAR-1L"
        )
        self.assertTrue(result["has_history"])
        self.assertEqual(result["delta"], 0.0)
        self.assertEqual(result["price_trend"], "same")
        self.assertEqual(result["delta_percent"], 0.0)

    def test_compare_quote_to_history_returns_history_list(self):
        """Includes recent history list in comparison result."""
        # Setup: rfq → po → po_line 99993
        rfq_id = "RFQ-TEST-HIST2"
        po_id = "PO-TEST-HIST2"
        insert_rfq(rfq_id, raw_message="Test", product="plywood",
                   qty=200.0, unit="sheet")
        insert_purchase_order(po_id, rfq_id, "S5",
                              po_number="PO-HIST2",
                              status="APPROVED", total_amount=340000.0)
        insert_po_line(99993, po_id, "PLY-COM-18MM", 200.0, 1700.0)
        insert_po_line(99992, po_id, "PLY-COM-18MM", 150.0, 1720.0)

        # Insert two price_history records
        with connect() as conn:
            conn.execute(
                """INSERT INTO price_history
                   (po_line_id, supplier_id, sku, purchase_date, qty, unit_price)
                   VALUES (?, ?, ?, ?, ?, ?),
                          (?, ?, ?, ?, ?, ?)""",
                (
                    99993, "S5", "PLY-COM-18MM",
                    "2026-01-02 10:00:00", 200.0, 1700.0,
                    99992, "S5", "PLY-COM-18MM",
                    "2026-01-01 10:00:00", 150.0, 1720.0,
                ),
            )
            conn.commit()

        result = self.service.compare_quote_to_history(
            current_price=1720.0, supplier_id="S5", sku="PLY-COM-18MM"
        )
        self.assertTrue(result["has_history"])
        self.assertEqual(len(result["history"]), 2)

    def test_record_confirmed_purchase_writes_to_price_history(self):
        """record_confirmed_purchase writes a valid price_history record."""
        rfq_id = "RFQ-TEST-WRITE"
        po_id = "PO-TEST-WRITE"
        insert_rfq(rfq_id, raw_message="Test", product="plywood",
                   qty=50.0, unit="sheet")
        insert_purchase_order(po_id, rfq_id, "S1",
                              po_number="PO-WRITE",
                              status="APPROVED", total_amount=82500.0)
        insert_po_line(99991, po_id, "PLY-COM-18MM", 50.0, 1650.0)

        # Now record the purchase (simulating what approve_po does)
        self.service.record_confirmed_purchase(
            po_line_id=99991, supplier_id="S1", sku="PLY-COM-18MM",
            qty=50.0, unit_price=1650.0,
        )
        result = self.service.get_last_purchase_price("S1", "PLY-COM-18MM")
        self.assertIsNotNone(result)
        self.assertEqual(float(result["unit_price"]), 1650.0)


if __name__ == "__main__":
    unittest.main()
