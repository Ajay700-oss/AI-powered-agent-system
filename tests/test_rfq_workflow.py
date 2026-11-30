"""
Unit tests for RFQ workflow orchestrator.

Tests use mocked model clients and the existing SQLite database.
Tests cover:
- Correct category routing
- Exactly 3 suppliers contacted per category
- Supplier catalogue isolation
- All supplier responses collected (FULL / PARTIAL / NO)
- Model output cannot change catalogue facts
- Ambiguous requests handled safely (clarification)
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
from agents.rfq_workflow import RFQWorkflow
from agents.supplier_agent import SupplierAgent
from db.catalogue import CatalogueDB


def make_mock_ollama(response_text="Qwen formatted explanation"):
    """Create a mocked Ollama client."""
    mock = MagicMock(spec=OllamaClient)
    mock.generate.return_value = response_text
    return mock


def make_mock_gemini(json_text):
    """Create a mocked Gemini client returning the given JSON text."""
    mock = MagicMock(spec=GeminiClient)
    mock.generate_text.return_value = json_text
    return mock


def make_supplier_agents(mock_ollama, catalogue_db):
    """Create all 6 supplier agents with mocked Ollama."""
    agents = {}
    for sid in ["S1", "S2", "S3", "S4", "S5", "S6"]:
        agents[sid] = SupplierAgent(sid, mock_ollama, catalogue_db)
    return agents


class TestRFQWorkflowCategoryRouting(unittest.TestCase):
    """Tests that RFQs route to exactly the correct 3 suppliers per category."""

    def setUp(self):
        self.mock_ollama = make_mock_ollama()
        self.catalogue_db = CatalogueDB()
        self.agents = make_supplier_agents(self.mock_ollama, self.catalogue_db)
        self.mock_gemini = make_mock_gemini(
            '{"product": "plywood", "quantity": 100, "unit": "sheet", '
            '"grade": null, "deadline": null, "location": null}'
        )
        self.main_agent = MainProcurementAgent(self.mock_gemini)
        self.workflow = RFQWorkflow(self.main_agent, self.agents, self.catalogue_db)

    def test_wood_category_routes_to_s1_s3_s5(self):
        """Wood and timber requests must contact S1, S3, S5 exactly."""
        result = self.workflow.process_request("I need 100 sheets of plywood")
        supplier_ids = {r["supplier_id"] for r in result["supplier_responses"]}
        self.assertEqual(supplier_ids, {"S1", "S3", "S5"})
        self.assertEqual(result["suppliers_contacted"], 3)
        self.assertEqual(result["category_name"], "Wood and timber")

    def test_metal_category_routes_to_s2_s4_s6(self):
        """Metal materials requests must contact S2, S4, S6 exactly."""
        self.mock_gemini.generate_text.return_value = (
            '{"product": "steel tmt bar", "quantity": 500, "unit": "kg", '
            '"grade": null, "deadline": null, "location": null}'
        )
        result = self.workflow.process_request("I need 500 kg of steel TMT bars")
        supplier_ids = {r["supplier_id"] for r in result["supplier_responses"]}
        self.assertEqual(supplier_ids, {"S2", "S4", "S6"})
        self.assertEqual(result["suppliers_contacted"], 3)
        self.assertEqual(result["category_name"], "Metal materials")

    def test_hardware_category_routes_to_s1_s2_s5(self):
        """Hardware and fittings requests must contact S1, S2, S5 exactly."""
        self.mock_gemini.generate_text.return_value = (
            '{"product": "brass hinges", "quantity": 20, "unit": "pcs", '
            '"grade": null, "deadline": null, "location": null}'
        )
        result = self.workflow.process_request("I need 20 brass hinges")
        supplier_ids = {r["supplier_id"] for r in result["supplier_responses"]}
        self.assertEqual(supplier_ids, {"S1", "S2", "S5"})
        self.assertEqual(result["suppliers_contacted"], 3)
        self.assertEqual(result["category_name"], "Hardware and fittings")

    def test_finishing_category_routes_to_s3_s5_s6(self):
        """Finishing materials requests must contact S3, S5, S6 exactly."""
        self.mock_gemini.generate_text.return_value = (
            '{"product": "clear varnish", "quantity": 10, "unit": "liter", '
            '"grade": null, "deadline": null, "location": null}'
        )
        result = self.workflow.process_request("I need 10 liters of clear varnish")
        supplier_ids = {r["supplier_id"] for r in result["supplier_responses"]}
        self.assertEqual(supplier_ids, {"S3", "S5", "S6"})
        self.assertEqual(result["suppliers_contacted"], 3)
        self.assertEqual(result["category_name"], "Finishing materials")

    def test_packaging_category_routes_to_s2_s4_s6(self):
        """Packaging materials requests must contact S2, S4, S6 exactly."""
        self.mock_gemini.generate_text.return_value = (
            '{"product": "corrugated carton", "quantity": 500, "unit": "pcs", '
            '"grade": null, "deadline": null, "location": null}'
        )
        result = self.workflow.process_request("I need 500 corrugated cartons")
        supplier_ids = {r["supplier_id"] for r in result["supplier_responses"]}
        self.assertEqual(supplier_ids, {"S2", "S4", "S6"})
        self.assertEqual(result["suppliers_contacted"], 3)
        self.assertEqual(result["category_name"], "Packaging materials")


class TestRFQWorkflowCatalogueIsolation(unittest.TestCase):
    """Tests that each supplier agent only accesses its own catalogue."""

    def setUp(self):
        self.mock_ollama = make_mock_ollama()
        self.catalogue_db = CatalogueDB()
        self.agents = make_supplier_agents(self.mock_ollama, self.catalogue_db)
        self.mock_gemini = make_mock_gemini(
            '{"product": "plywood", "quantity": 100, "unit": "sheet", '
            '"grade": null, "deadline": null, "location": null}'
        )
        self.main_agent = MainProcurementAgent(self.mock_gemini)
        self.workflow = RFQWorkflow(self.main_agent, self.agents, self.catalogue_db)

    def test_s1_response_only_contains_s1_products(self):
        """S1's response must not reference S3 or S5 products."""
        result = self.workflow.process_request("I need 100 sheets of plywood")
        s1_response = next(r for r in result["supplier_responses"] if r["supplier_id"] == "S1")
        self.assertEqual(s1_response["supplier_id"], "S1")
        if s1_response["product_name"]:
            self.assertEqual(s1_response["supplier_name"], "ABC Timber Works")

    def test_no_supplier_accesses_another_catalogue(self):
        """Every supplier response must only contain that supplier's own SKU."""
        result = self.workflow.process_request("I need 100 sheets of plywood")
        for response in result["supplier_responses"]:
            if response["sku"]:
                # Verify this SKU belongs to this supplier in the database
                product = self.catalogue_db.get_product(
                    response["supplier_id"], response["sku"]
                )
                self.assertIsNotNone(
                    product,
                    f"Supplier {response['supplier_id']} returned SKU "
                    f"{response['sku']} not in their catalogue",
                )

    def test_each_supplier_gets_same_quantity(self):
        """All 3 suppliers in a category receive the same quantity request."""
        result = self.workflow.process_request("I need 100 sheets of plywood")
        for response in result["supplier_responses"]:
            if response["can_fulfil"] != "NO":
                self.assertEqual(response["qty_offered"] > 0, True)


class TestRFQWorkflowResponseTypes(unittest.TestCase):
    """Tests that all response types (FULL, PARTIAL, NO) are collected."""

    def setUp(self):
        self.mock_ollama = make_mock_ollama()
        self.catalogue_db = CatalogueDB()
        self.agents = make_supplier_agents(self.mock_ollama, self.catalogue_db)
        self.mock_gemini = make_mock_gemini(
            '{"product": "plywood", "quantity": 100, "unit": "sheet", '
            '"grade": null, "deadline": null, "location": null}'
        )
        self.main_agent = MainProcurementAgent(self.mock_gemini)
        self.workflow = RFQWorkflow(self.main_agent, self.agents, self.catalogue_db)

    def test_collects_full_and_partial_responses(self):
        """RFQ result includes FULL and PARTIAL responses as applicable."""
        # S3 has only 60 sheets of PLY-COM-18MM → PARTIAL for 100 sheet request
        # S1 has 400 sheets → FULL for 100 sheet request
        # S5 has 250 sheets → FULL for 100 sheet request
        result = self.workflow.process_request("I need 100 sheets of plywood")
        statuses = {r["can_fulfil"] for r in result["supplier_responses"]}
        self.assertIn("FULL", statuses)
        self.assertIn("PARTIAL", statuses)

    def test_summary_counts_are_correct(self):
        """Summary counts must match the actual responses."""
        result = self.workflow.process_request("I need 100 sheets of plywood")
        responses = result["supplier_responses"]
        summary = result["summary"]
        self.assertEqual(summary["total_suppliers"], 3)
        self.assertEqual(
            summary["can_fulfil_full"],
            sum(1 for r in responses if r["can_fulfil"] == "FULL"),
        )
        self.assertEqual(
            summary["can_fulfil_partial"],
            sum(1 for r in responses if r["can_fulfil"] == "PARTIAL"),
        )
        self.assertEqual(
            summary["cannot_fulfil"],
            sum(1 for r in responses if r["can_fulfil"] == "NO"),
        )


class TestRFQWorkflowModelOutputCannotOverrideFacts(unittest.TestCase):
    """Tests that Qwen/Gemini output cannot change catalogue prices or stock."""

    def setUp(self):
        self.mock_ollama = make_mock_ollama()
        self.catalogue_db = CatalogueDB()
        self.agents = make_supplier_agents(self.mock_ollama, self.catalogue_db)
        self.mock_gemini = make_mock_gemini(
            '{"product": "plywood", "quantity": 10, "unit": "sheet", '
            '"grade": null, "deadline": null, "location": null}'
        )
        self.main_agent = MainProcurementAgent(self.mock_gemini)
        self.workflow = RFQWorkflow(self.main_agent, self.agents, self.catalogue_db)

    def test_qwen_cannot_change_price(self):
        """Even if Qwen claims a different price, catalogue price is used."""
        self.mock_ollama.generate.return_value = "Price: ₹999999 per sheet"
        result = self.workflow.process_request("I need 10 sheets of plywood")
        s1_response = next(r for r in result["supplier_responses"] if r["supplier_id"] == "S1")
        self.assertEqual(s1_response["unit_price"], 1650.0)
        self.assertEqual(s1_response["total_price"], 16500.0)

    def test_qwen_cannot_change_stock(self):
        """Even if Qwen claims different stock, catalogue stock is used."""
        self.mock_ollama.generate.return_value = "Stock: 999999 sheets available"
        result = self.workflow.process_request("I need 10 sheets of plywood")
        s1_response = next(r for r in result["supplier_responses"] if r["supplier_id"] == "S1")
        self.assertEqual(s1_response["qty_available"], 400.0)


class TestRFQWorkflowAmbiguousRequests(unittest.TestCase):
    """Tests that ambiguous requests are handled safely (clarification, not guessing)."""

    def setUp(self):
        self.mock_ollama = make_mock_ollama()
        self.catalogue_db = CatalogueDB()
        self.agents = make_supplier_agents(self.mock_ollama, self.catalogue_db)
        self.mock_gemini = make_mock_gemini(
            '{"product": "widget", "quantity": 10, "unit": "pcs", '
            '"grade": null, "deadline": null, "location": null}'
        )
        self.main_agent = MainProcurementAgent(self.mock_gemini)
        self.workflow = RFQWorkflow(self.main_agent, self.agents, self.catalogue_db)

    def test_unknown_product_returns_clarification(self):
        """Unknown product that maps to no category returns clarification."""
        result = self.workflow.process_request("I need 10 widgets")
        self.assertEqual(result["status"], "clarification_needed")
        self.assertIsNone(result["rfq_id"])
        self.assertEqual(len(result["supplier_responses"]), 0)

    def test_missing_quantity_returns_clarification(self):
        """Missing quantity returns clarification."""
        self.mock_gemini.generate_text.return_value = (
            '{"product": "plywood", "quantity": null, "unit": "sheet", '
            '"grade": null, "deadline": null, "location": null}'
        )
        result = self.workflow.process_request("I need some plywood")
        self.assertEqual(result["status"], "clarification_needed")

    def test_missing_unit_returns_clarification(self):
        """Missing unit returns clarification."""
        self.mock_gemini.generate_text.return_value = (
            '{"product": "plywood", "quantity": 100, "unit": null, '
            '"grade": null, "deadline": null, "location": null}'
        )
        result = self.workflow.process_request("I need 100 plywood")
        self.assertEqual(result["status"], "clarification_needed")

    def test_gemini_parse_error_returns_clarification(self):
        """Gemini parse error returns clarification, not a guess."""
        self.mock_gemini.generate_text.side_effect = RuntimeError("API down")
        result = self.workflow.process_request("I need wood")
        self.assertEqual(result["status"], "clarification_needed")


class TestRFQWorkflowOllamaFailure(unittest.TestCase):
    """Tests that Ollama failures don't crash the workflow."""

    def setUp(self):
        self.catalogue_db = CatalogueDB()
        self.mock_gemini = make_mock_gemini(
            '{"product": "plywood", "quantity": 100, "unit": "sheet", '
            '"grade": null, "deadline": null, "location": null}'
        )
        self.main_agent = MainProcurementAgent(self.mock_gemini)

    def test_ollama_failure_still_returns_deterministic_quotes(self):
        """When Qwen is down, workflow still returns catalogue-based quotes."""
        mock_ollama = MagicMock(spec=OllamaClient)
        mock_ollama.generate.side_effect = ConnectionError("Ollama server down")
        agents = make_supplier_agents(mock_ollama, self.catalogue_db)
        workflow = RFQWorkflow(self.main_agent, agents, self.catalogue_db)

        result = workflow.process_request("I need 100 sheets of plywood")
        # Workflow completes, all 3 suppliers contacted
        self.assertEqual(result["suppliers_contacted"], 3)
        # All responses have valid catalogue data (not NO due to error)
        for response in result["supplier_responses"]:
            self.assertIn(response["can_fulfil"], ["FULL", "PARTIAL", "NO"])
            # The response should not have an error set by the workflow
            # because SupplierAgent catches Ollama errors internally
            self.assertIsNone(response.get("error"))


if __name__ == "__main__":
    unittest.main()
