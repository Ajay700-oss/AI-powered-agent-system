"""
Unit tests for ShortageHandler (Feature B — Shortage Handling).

Tests use mocked supplier responses and the existing SQLite database.
No API keys, internet, or running Ollama server required.
"""

import os
import sys
import unittest

# Add project root to path
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)

from services.shortage_handler import ShortageHandler
from db.catalogue import CatalogueDB


def make_response(
    supplier_id, supplier_name, sku, product_name, can_fulfil,
    qty_available, qty_offered, unit_price, delivery_days, error=None,
):
    """Helper to create a supplier response dict."""
    return {
        "supplier_id": supplier_id,
        "supplier_name": supplier_name,
        "sku": sku,
        "product_name": product_name,
        "category": 1,
        "unit_price": unit_price,
        "total_price": (unit_price or 0) * (qty_offered or 0),
        "qty_available": qty_available,
        "qty_offered": qty_offered,
        "unit": "sheet",
        "delivery_days": delivery_days,
        "quality_grade": "Commercial",
        "can_fulfil": can_fulfil,
        "explanation": "",
        "error": error,
    }


class TestShortageHandler(unittest.TestCase):
    """Tests for shortage detection and split-order calculation."""

    def setUp(self):
        self.catalogue_db = CatalogueDB()
        self.handler = ShortageHandler(self.catalogue_db)

    def test_detect_shortages_full_fulfilment(self):
        """No shortages when all suppliers fulfil fully."""
        responses = [
            make_response("S1", "ABC Timber Works", "PLY-COM-18MM",
                          "Commercial Grade Plywood 18mm", "FULL",
                          400.0, 100.0, 1650.0, 5),
        ]
        shortages = self.handler.detect_shortages(responses, 100.0)
        self.assertEqual(len(shortages), 0)

    def test_detect_shortages_partial(self):
        """Detects PARTIAL shortage when supplier has limited stock."""
        responses = [
            make_response("S3", "Plywood & Finishing Co", "PLY-COM-18MM",
                          "Commercial Grade Plywood 18mm", "PARTIAL",
                          60.0, 60.0, 1580.0, 3),
        ]
        shortages = self.handler.detect_shortages(responses, 100.0)
        self.assertEqual(len(shortages), 1)
        self.assertEqual(shortages[0]["supplier_id"], "S3")
        self.assertEqual(shortages[0]["can_fulfil"], "PARTIAL")
        self.assertEqual(shortages[0]["shortage"], 40.0)

    def test_detect_shortages_no_supply(self):
        """Detects NO shortage when supplier cannot supply."""
        responses = [
            make_response("S2", "Steel & Metal Traders", "PLY-COM-18MM",
                          None, "NO", None, 0.0, None, None,
                          error=None),
        ]
        shortages = self.handler.detect_shortages(responses, 100.0)
        self.assertEqual(len(shortages), 1)
        self.assertEqual(shortages[0]["can_fulfil"], "NO")

    def test_detect_shortages_supplier_error(self):
        """Detects shortage when supplier agent errors."""
        responses = [
            make_response("S1", "ABC Timber Works", "PLY-COM-18MM",
                          None, "NO", None, 0.0, None, None,
                          error="Ollama connection failed"),
        ]
        shortages = self.handler.detect_shortages(responses, 100.0)
        self.assertEqual(len(shortages), 1)
        self.assertEqual(shortages[0]["can_fulfil"], "ERROR")

    def test_calculate_split_options_coverable(self):
        """Calculates split options when alternative suppliers can cover."""
        shortages = [
            {
                "supplier_id": "S3",
                "supplier_name": "Plywood & Finishing Co",
                "sku": "PLY-COM-18MM",
                "product_name": "Commercial Grade Plywood 18mm",
                "shortage": 40.0,
                "can_fulfil": "PARTIAL",
            }
        ]
        all_responses = [
            make_response("S1", "ABC Timber Works", "PLY-COM-18MM",
                          "Commercial Grade Plywood 18mm", "FULL",
                          400.0, 100.0, 1650.0, 5),
            make_response("S5", "Universal Hardware & Wood", "PLY-COM-18MM",
                          "Commercial Grade Plywood 18mm", "FULL",
                          250.0, 100.0, 1720.0, 7),
        ]
        options = self.handler.calculate_split_options(
            shortages, all_responses, 40.0
        )
        self.assertEqual(len(options), 1)
        self.assertTrue(options[0]["covers_full_quantity"])
        self.assertEqual(options[0]["sku"], "PLY-COM-18MM")
        # Should pick cheapest (S1 at ₹1650 vs S5 at ₹1720)
        self.assertEqual(options[0]["suppliers"][0]["supplier_id"], "S1")
        self.assertEqual(options[0]["total_cost"], 40.0 * 1650.0)

    def test_calculate_split_options_not_coverable(self):
        """Returns coverable=False when no alternative can cover shortage."""
        shortages = [
            {
                "supplier_id": "S3",
                "supplier_name": "Plywood & Finishing Co",
                "sku": "UNIQUE-SKU",
                "product_name": "Unique Product",
                "shortage": 100.0,
                "can_fulfil": "NO",
            }
        ]
        all_responses = []  # No alternatives
        options = self.handler.calculate_split_options(
            shortages, all_responses, 100.0
        )
        self.assertEqual(len(options), 1)
        self.assertFalse(options[0]["covers_full_quantity"])

    def test_should_recommend_split_primary_full_cheaper_split(self):
        """Does NOT recommend split when primary full-fill is cheaper."""
        primary = make_response("S1", "ABC Timber Works", "PLY-COM-18MM",
                                "Plywood", "FULL", 400.0, 100.0, 1650.0, 5)
        split_options = [
            {
                "covers_full_quantity": True,
                "total_cost": 170000.0,  # More expensive than primary (165000)
                "suppliers": [],
            }
        ]
        result = self.handler.should_recommend_split(
            split_options, primary, 100.0
        )
        self.assertFalse(result)

    def test_should_recommend_split_primary_full_split_cheaper(self):
        """Recommends split when it's cheaper than primary full-fill."""
        primary = make_response("S5", "Universal Hardware & Wood", "PLY-COM-18MM",
                                "Plywood", "FULL", 250.0, 100.0, 1720.0, 7)
        split_options = [
            {
                "covers_full_quantity": True,
                "total_cost": 165000.0,  # Cheaper than primary (172000)
                "suppliers": [],
            }
        ]
        result = self.handler.should_recommend_split(
            split_options, primary, 100.0
        )
        self.assertTrue(result)

    def test_should_recommend_split_primary_partial_necessary(self):
        """Recommends split when primary is partial and split covers full."""
        primary = make_response("S3", "Plywood & Finishing Co", "PLY-COM-18MM",
                                "Plywood", "PARTIAL", 60.0, 60.0, 1580.0, 3)
        split_options = [
            {
                "covers_full_quantity": True,
                "total_cost": 165000.0,
                "suppliers": [],
            }
        ]
        result = self.handler.should_recommend_split(
            split_options, primary, 100.0
        )
        self.assertTrue(result)

    def test_should_recommend_split_no_coverable_option(self):
        """Does NOT recommend split when no option covers full quantity."""
        primary = make_response("S3", "Plywood & Finishing Co", "PLY-COM-18MM",
                                "Plywood", "PARTIAL", 60.0, 60.0, 1580.0, 3)
        split_options = [
            {
                "covers_full_quantity": False,
                "total_cost": None,
                "suppliers": [],
            }
        ]
        result = self.handler.should_recommend_split(
            split_options, primary, 100.0
        )
        self.assertFalse(result)

    def test_split_option_sorting_by_cost(self):
        """Split options are sorted by total cost (ascending)."""
        # Request 200 qty — S1 has 100 available (₹1650), S5 has 100 available
        # (₹1720). Greedy allocation uses cheapest first: S1 for 100, then
        # S5 for 100. Both are in the SAME option.
        shortages = [
            {
                "supplier_id": "S3",
                "supplier_name": "Plywood & Finishing Co",
                "sku": "PLY-COM-18MM",
                "product_name": "Plywood",
                "shortage": 200.0,
                "can_fulfil": "NO",
            }
        ]
        all_responses = [
            make_response("S5", "Universal Hardware & Wood", "PLY-COM-18MM",
                          "Plywood", "FULL", 250.0, 100.0, 1720.0, 7),
            make_response("S1", "ABC Timber Works", "PLY-COM-18MM",
                          "Plywood", "FULL", 400.0, 100.0, 1650.0, 5),
        ]
        options = self.handler.calculate_split_options(
            shortages, all_responses, 200.0
        )
        # Should have one coverable option using both suppliers
        self.assertEqual(len(options), 1)
        self.assertTrue(options[0]["covers_full_quantity"])
        # S1 (cheaper at ₹1650) should be listed first in suppliers
        self.assertEqual(options[0]["suppliers"][0]["supplier_id"], "S1")
        self.assertEqual(options[0]["suppliers"][0]["qty_to_order"], 100.0)
        self.assertEqual(options[0]["suppliers"][1]["supplier_id"], "S5")
        self.assertEqual(options[0]["suppliers"][1]["qty_to_order"], 100.0)
        self.assertEqual(options[0]["total_cost"], 100.0 * 1650.0 + 100.0 * 1720.0)


if __name__ == "__main__":
    unittest.main()
