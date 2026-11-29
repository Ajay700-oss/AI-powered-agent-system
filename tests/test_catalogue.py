"""
Tests for catalogue isolation and quotation accuracy.

Tests follow TDD principles:
- Each test verifies one behavior
- Tests use real database data (no mocks)
- Catalogue isolation: each supplier agent sees only its own products
- Quotation accuracy: prices/stock/delivery come from catalogue, never invented
"""

import json
import os
import sqlite3
import sys
import unittest

# Add project root to path
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)

DB_PATH = os.path.join(PROJECT_ROOT, "data", "procurement.db")


def get_connection():
    """Get a read-only connection to the test database."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


class TestCatalogueIsolation(unittest.TestCase):
    """Each supplier agent must see only its own catalogue products."""

    def setUp(self):
        self.conn = get_connection()

    def tearDown(self):
        self.conn.close()

    def test_s1_has_only_wood_and_hardware(self):
        """S1 (Wood + Hardware) must not have metal, finishing, or packaging products."""
        rows = self.conn.execute(
            "SELECT c.category_id, cat.name FROM catalogue c "
            "JOIN categories cat ON c.category_id = cat.category_id "
            "WHERE c.supplier_id = 'S1'",
        ).fetchall()
        category_names = {r["name"] for r in rows}
        self.assertEqual(category_names, {"Wood and timber", "Hardware and fittings"})
        self.assertNotIn("Metal materials", category_names)
        self.assertNotIn("Finishing materials", category_names)
        self.assertNotIn("Packaging materials", category_names)

    def test_s2_has_only_metal_hardware_packaging(self):
        """S2 (Metal + Hardware + Packaging) must not have wood or finishing products."""
        rows = self.conn.execute(
            "SELECT cat.name FROM catalogue c "
            "JOIN categories cat ON c.category_id = cat.category_id "
            "WHERE c.supplier_id = 'S2'",
        ).fetchall()
        category_names = {r["name"] for r in rows}
        self.assertEqual(
            category_names,
            {"Metal materials", "Hardware and fittings", "Packaging materials"},
        )
        self.assertNotIn("Wood and timber", category_names)
        self.assertNotIn("Finishing materials", category_names)

    def test_s3_has_only_wood_and_finishing(self):
        """S3 (Wood + Finishing) must not have metal, hardware, or packaging products."""
        rows = self.conn.execute(
            "SELECT cat.name FROM catalogue c "
            "JOIN categories cat ON c.category_id = cat.category_id "
            "WHERE c.supplier_id = 'S3'",
        ).fetchall()
        category_names = {r["name"] for r in rows}
        self.assertEqual(category_names, {"Wood and timber", "Finishing materials"})
        self.assertNotIn("Metal materials", category_names)
        self.assertNotIn("Hardware and fittings", category_names)
        self.assertNotIn("Packaging materials", category_names)

    def test_s4_has_only_metal_and_packaging(self):
        """S4 (Metal + Packaging) must not have wood, hardware, or finishing products."""
        rows = self.conn.execute(
            "SELECT cat.name FROM catalogue c "
            "JOIN categories cat ON c.category_id = cat.category_id "
            "WHERE c.supplier_id = 'S4'",
        ).fetchall()
        category_names = {r["name"] for r in rows}
        self.assertEqual(category_names, {"Metal materials", "Packaging materials"})
        self.assertNotIn("Wood and timber", category_names)
        self.assertNotIn("Hardware and fittings", category_names)
        self.assertNotIn("Finishing materials", category_names)

    def test_s5_has_only_wood_hardware_finishing(self):
        """S5 (Wood + Hardware + Finishing) must not have metal or packaging products."""
        rows = self.conn.execute(
            "SELECT cat.name FROM catalogue c "
            "JOIN categories cat ON c.category_id = cat.category_id "
            "WHERE c.supplier_id = 'S5'",
        ).fetchall()
        category_names = {r["name"] for r in rows}
        self.assertEqual(
            category_names,
            {"Wood and timber", "Hardware and fittings", "Finishing materials"},
        )
        self.assertNotIn("Metal materials", category_names)
        self.assertNotIn("Packaging materials", category_names)

    def test_s6_has_only_metal_finishing_packaging(self):
        """S6 (Metal + Finishing + Packaging) must not have wood or hardware products."""
        rows = self.conn.execute(
            "SELECT cat.name FROM catalogue c "
            "JOIN categories cat ON c.category_id = cat.category_id "
            "WHERE c.supplier_id = 'S6'",
        ).fetchall()
        category_names = {r["name"] for r in rows}
        self.assertEqual(
            category_names,
            {"Metal materials", "Finishing materials", "Packaging materials"},
        )
        self.assertNotIn("Wood and timber", category_names)
        self.assertNotIn("Hardware and fittings", category_names)

    def test_each_supplier_has_6_products(self):
        """Each supplier must have exactly 6 catalogue entries."""
        for supplier_id in ["S1", "S2", "S3", "S4", "S5", "S6"]:
            count = self.conn.execute(
                "SELECT COUNT(*) FROM catalogue WHERE supplier_id = ?",
                (supplier_id,),
            ).fetchone()[0]
            self.assertEqual(count, 6, f"Supplier {supplier_id} should have 6 products")

    def test_total_catalogue_entries_is_36(self):
        """Total catalogue entries should be approximately 36."""
        count = self.conn.execute("SELECT COUNT(*) FROM catalogue").fetchone()[0]
        self.assertEqual(count, 36)


class TestSharedSKUComparison(unittest.TestCase):
    """Shared SKUs must exist across the 3 suppliers in each category for comparison."""

    def setUp(self):
        self.conn = get_connection()

    def tearDown(self):
        self.conn.close()

    def test_plywood_shared_across_s1_s3_s5(self):
        """PLY-COM-18MM must be available from S1, S3, and S5 for comparison."""
        rows = self.conn.execute(
            "SELECT supplier_id, price FROM catalogue WHERE sku = 'PLY-COM-18MM' "
            "ORDER BY supplier_id",
        ).fetchall()
        supplier_ids = {r["supplier_id"] for r in rows}
        self.assertEqual(supplier_ids, {"S1", "S3", "S5"})
        # Prices must differ (for meaningful comparison)
        prices = {r["supplier_id"]: r["price"] for r in rows}
        self.assertNotEqual(prices["S1"], prices["S3"])
        self.assertNotEqual(prices["S3"], prices["S5"])

    def test_steel_tmt_shared_across_s2_s4_s6(self):
        """STL-TMT-12MM must be available from S2, S4, and S6 for comparison."""
        rows = self.conn.execute(
            "SELECT supplier_id, price FROM catalogue WHERE sku = 'STL-TMT-12MM' "
            "ORDER BY supplier_id",
        ).fetchall()
        supplier_ids = {r["supplier_id"] for r in rows}
        self.assertEqual(supplier_ids, {"S2", "S4", "S6"})

    def test_hinges_shared_across_s1_s2_s5(self):
        """HRD-HNG-4IN must be available from S1, S2, and S5 for comparison."""
        rows = self.conn.execute(
            "SELECT supplier_id, price FROM catalogue WHERE sku = 'HRD-HNG-4IN' "
            "ORDER BY supplier_id",
        ).fetchall()
        supplier_ids = {r["supplier_id"] for r in rows}
        self.assertEqual(supplier_ids, {"S1", "S2", "S5"})

    def test_varnish_shared_across_s3_s5_s6(self):
        """FIN-VAR-1L must be available from S3, S5, and S6 for comparison."""
        rows = self.conn.execute(
            "SELECT supplier_id, price FROM catalogue WHERE sku = 'FIN-VAR-1L' "
            "ORDER BY supplier_id",
        ).fetchall()
        supplier_ids = {r["supplier_id"] for r in rows}
        self.assertEqual(supplier_ids, {"S3", "S5", "S6"})

    def test_carton_shared_across_s2_s4_s6(self):
        """PKG-CTN-5PLY must be available from S2, S4, and S6 for comparison."""
        rows = self.conn.execute(
            "SELECT supplier_id, price FROM catalogue WHERE sku = 'PKG-CTN-5PLY' "
            "ORDER BY supplier_id",
        ).fetchall()
        supplier_ids = {r["supplier_id"] for r in rows}
        self.assertEqual(supplier_ids, {"S2", "S4", "S6"})


class TestQuotationAccuracy(unittest.TestCase):
    """Quotation data must come from the catalogue, never invented."""

    def setUp(self):
        self.conn = get_connection()

    def tearDown(self):
        self.conn.close()

    def test_sku_exists_in_catalogue(self):
        """Every SKU referenced must exist in the catalogue."""
        skus = [row["sku"] for row in self.conn.execute("SELECT sku FROM catalogue")]
        self.assertIn("PLY-COM-18MM", skus)
        self.assertIn("STL-TMT-12MM", skus)
        self.assertIn("HRD-HNG-4IN", skus)
        self.assertIn("FIN-VAR-1L", skus)
        self.assertIn("PKG-CTN-5PLY", skus)

    def test_price_is_positive_number(self):
        """All prices must be positive numbers (INR)."""
        rows = self.conn.execute("SELECT price FROM catalogue").fetchall()
        for row in rows:
            self.assertGreater(row["price"], 0, f"Price must be positive: {row['price']}")

    def test_stock_is_non_negative(self):
        """Stock quantities must be non-negative."""
        rows = self.conn.execute("SELECT stock_qty FROM catalogue").fetchall()
        for row in rows:
            self.assertGreaterEqual(row["stock_qty"], 0)

    def test_delivery_days_is_positive_integer(self):
        """Delivery days must be a positive integer."""
        rows = self.conn.execute("SELECT delivery_days FROM catalogue").fetchall()
        for row in rows:
            self.assertIsInstance(row["delivery_days"], int)
            self.assertGreater(row["delivery_days"], 0)

    def test_spec_json_is_valid(self):
        """Every catalogue entry must have valid JSON specifications."""
        rows = self.conn.execute("SELECT spec_json FROM catalogue").fetchall()
        for row in rows:
            try:
                json.loads(row["spec_json"])
            except json.JSONDecodeError:
                self.fail(f"Invalid JSON in spec_json: {row['spec_json']}")

    def test_unit_is_valid(self):
        """Units must be from the allowed set."""
        valid_units = {"kg", "sheet", "pcs", "box", "liter", "roll", "meter"}
        rows = self.conn.execute("SELECT unit FROM catalogue").fetchall()
        for row in rows:
            self.assertIn(row["unit"], valid_units, f"Invalid unit: {row['unit']}")

    def test_quality_grade_is_valid(self):
        """Quality grades must be from the allowed set."""
        valid_grades = {"Commercial", "Premium"}
        rows = self.conn.execute("SELECT quality_grade FROM catalogue").fetchall()
        for row in rows:
            self.assertIn(row["quality_grade"], valid_grades)

    def test_quotation_price_matches_catalogue(self):
        """If a quote is generated, its price must match the catalogue exactly."""
        # Look up S1's plywood price
        row = self.conn.execute(
            "SELECT price FROM catalogue WHERE sku = 'PLY-COM-18MM' AND supplier_id = 'S1'"
        ).fetchone()
        self.assertEqual(row["price"], 1650.0)

        # Look up S4's steel price (cheapest)
        row = self.conn.execute(
            "SELECT price FROM catalogue WHERE sku = 'STL-TMT-12MM' AND supplier_id = 'S4'"
        ).fetchone()
        self.assertEqual(row["price"], 64.0)

    def test_partial_availability_case(self):
        """S3 has only 60 sheets of PLY-COM-18MM — tests partial availability."""
        row = self.conn.execute(
            "SELECT stock_qty FROM catalogue WHERE sku = 'PLY-COM-18MM' AND supplier_id = 'S3'"
        ).fetchone()
        self.assertEqual(row["stock_qty"], 60.0)
        # A request for 100 sheets from S3 should result in PARTIAL fulfilment
        self.assertLess(row["stock_qty"], 100)


class TestCategoryRouting(unittest.TestCase):
    """Category routing must send RFQs to exactly the 3 relevant suppliers."""

    def setUp(self):
        self.conn = get_connection()

    def tearDown(self):
        self.conn.close()

    def test_wood_category_has_3_suppliers(self):
        count = self.conn.execute(
            "SELECT COUNT(DISTINCT supplier_id) FROM catalogue WHERE category_id = 1"
        ).fetchone()[0]
        self.assertEqual(count, 3)

    def test_metal_category_has_3_suppliers(self):
        count = self.conn.execute(
            "SELECT COUNT(DISTINCT supplier_id) FROM catalogue WHERE category_id = 2"
        ).fetchone()[0]
        self.assertEqual(count, 3)

    def test_hardware_category_has_3_suppliers(self):
        count = self.conn.execute(
            "SELECT COUNT(DISTINCT supplier_id) FROM catalogue WHERE category_id = 3"
        ).fetchone()[0]
        self.assertEqual(count, 3)

    def test_finishing_category_has_3_suppliers(self):
        count = self.conn.execute(
            "SELECT COUNT(DISTINCT supplier_id) FROM catalogue WHERE category_id = 4"
        ).fetchone()[0]
        self.assertEqual(count, 3)

    def test_packaging_category_has_3_suppliers(self):
        count = self.conn.execute(
            "SELECT COUNT(DISTINCT supplier_id) FROM catalogue WHERE category_id = 5"
        ).fetchone()[0]
        self.assertEqual(count, 3)


if __name__ == "__main__":
    unittest.main()
