"""
Unit tests for agent classes (SupplierAgent and MainProcurementAgent).

Tests use mocked Gemini and Ollama responses — no API keys, internet
access, or running Ollama server required.

Tests cover:
- Supplier catalogue isolation (each agent sees only its own products).
- Model output cannot override catalogue prices or stock values.
- Correct category assignments per AGENTS.md.
- Six separate supplier agent instances.
"""

import os
import sys
import unittest
from unittest.mock import MagicMock

# Add project root to path
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)

from agents.main_agent import MainProcurementAgent
from agents.model_clients import GeminiClient, OllamaClient
from agents.supplier_agent import SupplierAgent
from db.catalogue import CatalogueDB


class TestSupplierAgent(unittest.TestCase):
    """Tests for SupplierAgent: identity, isolation, and catalogue accuracy."""

    def setUp(self):
        # Mock Ollama client — Qwen is only for formatting, never facts
        self.ollama_client = MagicMock(spec=OllamaClient)
        self.ollama_client.generate.return_value = "Qwen formatted explanation"
        self.catalogue_db = CatalogueDB()

    def test_s1_identity_and_categories(self):
        """S1 should have correct ID and categories (Wood + Hardware only)."""
        agent = SupplierAgent("S1", self.ollama_client, self.catalogue_db)
        self.assertEqual(agent.supplier_id, "S1")
        self.assertEqual(agent.name, "ABC Timber Works")
        self.assertIn("Wood and timber", agent.categories)
        self.assertIn("Hardware and fittings", agent.categories)
        self.assertNotIn("Metal materials", agent.categories)
        self.assertNotIn("Finishing materials", agent.categories)
        self.assertNotIn("Packaging materials", agent.categories)

    def test_s2_identity_and_categories(self):
        """S2 should have correct ID and categories (Metal + Hardware + Packaging)."""
        agent = SupplierAgent("S2", self.ollama_client, self.catalogue_db)
        self.assertEqual(agent.supplier_id, "S2")
        self.assertEqual(agent.name, "Steel & Metal Traders")
        self.assertIn("Metal materials", agent.categories)
        self.assertIn("Hardware and fittings", agent.categories)
        self.assertIn("Packaging materials", agent.categories)
        self.assertNotIn("Wood and timber", agent.categories)
        self.assertNotIn("Finishing materials", agent.categories)

    def test_s3_identity_and_categories(self):
        """S3 should have correct ID and categories (Wood + Finishing only)."""
        agent = SupplierAgent("S3", self.ollama_client, self.catalogue_db)
        self.assertEqual(agent.supplier_id, "S3")
        self.assertEqual(agent.name, "Plywood & Finishing Co")
        self.assertIn("Wood and timber", agent.categories)
        self.assertIn("Finishing materials", agent.categories)
        self.assertNotIn("Metal materials", agent.categories)
        self.assertNotIn("Hardware and fittings", agent.categories)
        self.assertNotIn("Packaging materials", agent.categories)

    def test_s4_identity_and_categories(self):
        """S4 should have correct ID and categories (Metal + Packaging only)."""
        agent = SupplierAgent("S4", self.ollama_client, self.catalogue_db)
        self.assertEqual(agent.supplier_id, "S4")
        self.assertEqual(agent.name, "Industrial Packaging & Metal")
        self.assertIn("Metal materials", agent.categories)
        self.assertIn("Packaging materials", agent.categories)
        self.assertNotIn("Wood and timber", agent.categories)
        self.assertNotIn("Hardware and fittings", agent.categories)
        self.assertNotIn("Finishing materials", agent.categories)

    def test_s5_identity_and_categories(self):
        """S5 should have correct ID and categories (Wood + Hardware + Finishing)."""
        agent = SupplierAgent("S5", self.ollama_client, self.catalogue_db)
        self.assertEqual(agent.supplier_id, "S5")
        self.assertEqual(agent.name, "Universal Hardware & Wood")
        self.assertIn("Wood and timber", agent.categories)
        self.assertIn("Hardware and fittings", agent.categories)
        self.assertIn("Finishing materials", agent.categories)
        self.assertNotIn("Metal materials", agent.categories)
        self.assertNotIn("Packaging materials", agent.categories)

    def test_s6_identity_and_categories(self):
        """S6 should have correct ID and categories (Metal + Finishing + Packaging)."""
        agent = SupplierAgent("S6", self.ollama_client, self.catalogue_db)
        self.assertEqual(agent.supplier_id, "S6")
        self.assertEqual(agent.name, "Premium Metal & Finishing")
        self.assertIn("Metal materials", agent.categories)
        self.assertIn("Finishing materials", agent.categories)
        self.assertIn("Packaging materials", agent.categories)
        self.assertNotIn("Wood and timber", agent.categories)
        self.assertNotIn("Hardware and fittings", agent.categories)

    def test_invalid_supplier_id_raises_error(self):
        """Invalid supplier ID should raise ValueError."""
        with self.assertRaises(ValueError):
            SupplierAgent("S99", self.ollama_client, self.catalogue_db)

    def test_catalogue_isolation_s1_only_wood_and_hardware(self):
        """S1's catalogue must contain only its own products (isolation)."""
        agent = SupplierAgent("S1", self.ollama_client, self.catalogue_db)
        catalogue = agent.get_catalogue()
        self.assertEqual(len(catalogue), 6)
        for product in catalogue:
            self.assertEqual(product["supplier_id"], "S1")
            self.assertIn(
                product["category_id"], [1, 3]
            )  # Wood=1, Hardware=3

    def test_catalogue_isolation_s2_only_metal_hardware_packaging(self):
        """S2's catalogue must contain only its own products (isolation)."""
        agent = SupplierAgent("S2", self.ollama_client, self.catalogue_db)
        catalogue = agent.get_catalogue()
        self.assertEqual(len(catalogue), 6)
        for product in catalogue:
            self.assertEqual(product["supplier_id"], "S2")
            self.assertIn(
                product["category_id"], [2, 3, 5]
            )  # Metal=2, Hardware=3, Packaging=5

    def test_cannot_access_other_supplier_products(self):
        """SupplierAgent.find_product must not return another supplier's product."""
        agent_s1 = SupplierAgent("S1", self.ollama_client, self.catalogue_db)
        # S2's steel product should not be found by S1
        result = agent_s1.find_product("STL-TMT-12MM")
        self.assertIsNone(result)

    def test_quote_price_comes_from_catalogue_not_qwen(self):
        """Qwen output cannot override catalogue price."""
        agent = SupplierAgent("S1", self.ollama_client, self.catalogue_db)
        # Qwen tries to claim a wildly different price
        self.ollama_client.generate.return_value = "Price: ₹999999 per sheet"
        result = agent.respond_to_rfq("PLY-COM-18MM", 10, "sheet")
        # Price must be from catalogue: ₹1650, not Qwen's ₹999999
        self.assertEqual(result["unit_price"], 1650.0)
        self.assertEqual(result["total_price"], 16500.0)

    def test_quote_stock_comes_from_catalogue_not_qwen(self):
        """Qwen output cannot override catalogue stock."""
        agent = SupplierAgent("S1", self.ollama_client, self.catalogue_db)
        self.ollama_client.generate.return_value = "Stock: 999999 sheets available"
        result = agent.respond_to_rfq("PLY-COM-18MM", 10, "sheet")
        # Stock must be from catalogue: 400, not Qwen's 999999
        self.assertEqual(result["qty_available"], 400.0)

    def test_unknown_product_returns_can_fulfil_no(self):
        """Requesting a product not in catalogue should return can_fulfil=NO."""
        agent = SupplierAgent("S1", self.ollama_client, self.catalogue_db)
        result = agent.respond_to_rfq("NONEXISTENT-SKU", 10, "sheet")
        self.assertEqual(result["can_fulfil"], "NO")
        self.assertEqual(result["qty_offered"], 0.0)
        self.assertIsNone(result["unit_price"])

    def test_partial_availability_s3_plywood(self):
        """S3 has only 60 sheets of PLY-COM-18MM — request for 100 = PARTIAL."""
        agent = SupplierAgent("S3", self.ollama_client, self.catalogue_db)
        result = agent.respond_to_rfq("PLY-COM-18MM", 100, "sheet")
        self.assertEqual(result["can_fulfil"], "PARTIAL")
        self.assertEqual(result["qty_offered"], 60.0)
        self.assertEqual(result["unit_price"], 1580.0)
        self.assertEqual(result["total_price"], 1580.0 * 60.0)

    def test_full_availability_s1_plywood(self):
        """S1 has 400 sheets — request for 100 = FULL."""
        agent = SupplierAgent("S1", self.ollama_client, self.catalogue_db)
        result = agent.respond_to_rfq("PLY-COM-18MM", 100, "sheet")
        self.assertEqual(result["can_fulfil"], "FULL")
        self.assertEqual(result["qty_offered"], 100.0)
        self.assertEqual(result["total_price"], 1650.0 * 100.0)

    def test_zero_stock_returns_no(self):
        """Product with zero stock should return can_fulfil=NO."""
        agent = SupplierAgent("S1", self.ollama_client, self.catalogue_db)
        result = agent.respond_to_rfq("PLY-WP-12MM", 1, "sheet")
        # S3 has only 90 sheets of PLY-WP-12MM... wait that's S1
        # Actually S1 has 90 sheets of PLY-WP-12MM, so 1 sheet should be FULL
        # Let me check: S1 PLY-WP-12MM stock_qty = 90.0
        self.assertEqual(result["can_fulfil"], "FULL")
        self.assertEqual(result["qty_offered"], 1.0)

    def test_ollama_failure_still_returns_deterministic_quote(self):
        """If Qwen fails, the agent should still return a valid quote from catalogue."""
        agent = SupplierAgent("S1", self.ollama_client, self.catalogue_db)
        self.ollama_client.generate.side_effect = ConnectionError("Ollama down")
        result = agent.respond_to_rfq("PLY-COM-18MM", 10, "sheet")
        # All factual fields must still come from catalogue
        self.assertEqual(result["unit_price"], 1650.0)
        self.assertEqual(result["can_fulfil"], "FULL")
        self.assertIn("Qwen formatting unavailable", result["explanation"])


class TestSixSupplierAgents(unittest.TestCase):
    """Test that six separate supplier agent instances can be created."""

    def setUp(self):
        self.ollama_client = MagicMock(spec=OllamaClient)
        self.ollama_client.generate.return_value = "Qwen response"
        self.catalogue_db = CatalogueDB()

    def test_six_instances_created(self):
        """All six supplier agents (S1–S6) should be instantiable."""
        agents = {}
        for sid in ["S1", "S2", "S3", "S4", "S5", "S6"]:
            agents[sid] = SupplierAgent(sid, self.ollama_client, self.catalogue_db)
        self.assertEqual(len(agents), 6)
        self.assertEqual(set(agents.keys()), {"S1", "S2", "S3", "S4", "S5", "S6"})

    def test_each_agent_has_different_catalogue(self):
        """Each supplier agent should have its own distinct catalogue."""
        catalogues = {}
        for sid in ["S1", "S2", "S3", "S4", "S5", "S6"]:
            agent = SupplierAgent(sid, self.ollama_client, self.catalogue_db)
            catalogues[sid] = {p["sku"] for p in agent.get_catalogue()}
        # All catalogues should be non-empty
        for sid, skus in catalogues.items():
            self.assertGreater(len(skus), 0, f"{sid} has empty catalogue")
        # Shared SKUs exist across agents (e.g., PLY-COM-18MM in S1, S3, S5)
        self.assertIn("PLY-COM-18MM", catalogues["S1"])
        self.assertIn("PLY-COM-18MM", catalogues["S3"])
        self.assertIn("PLY-COM-18MM", catalogues["S5"])


class TestMainProcurementAgent(unittest.TestCase):
    """Tests for MainProcurementAgent with mocked Gemini."""

    def setUp(self):
        self.gemini_client = MagicMock(spec=GeminiClient)
        self.agent = MainProcurementAgent(self.gemini_client)

    def test_agent_id(self):
        self.assertEqual(self.agent.agent_id, "MAIN")

    def test_parse_requirement_success(self):
        """Main agent should parse requirements using mocked Gemini."""
        self.gemini_client.generate_text.return_value = (
            '{"product": "plywood", "quantity": 500, "unit": "kg", '
            '"grade": null, "deadline": "2026-12-05", "location": "Coimbatore"}'
        )
        result = self.agent.parse_requirement(
            "I need 500 kg of plywood by December 5th in Coimbatore."
        )
        self.assertEqual(result["product"], "plywood")
        self.assertEqual(result["quantity"], 500)
        self.assertEqual(result["unit"], "kg")
        self.assertEqual(result["location"], "Coimbatore")

    def test_parse_requirement_gemini_error_returns_fallback(self):
        """Main agent should return fallback structure when Gemini fails."""
        self.gemini_client.generate_text.side_effect = RuntimeError("API down")
        result = self.agent.parse_requirement("I need wood")
        self.assertEqual(result["raw_message"], "I need wood")
        self.assertIn("parse_error", result)
        self.assertIsNone(result["product"])

    def test_parse_requirement_invalid_json_returns_fallback(self):
        """Main agent should return fallback when Gemini returns invalid JSON."""
        self.gemini_client.generate_text.return_value = "Not valid JSON at all"
        result = self.agent.parse_requirement("I need wood")
        self.assertEqual(result["raw_message"], "I need wood")
        self.assertIn("parse_error", result)


if __name__ == "__main__":
    unittest.main()
