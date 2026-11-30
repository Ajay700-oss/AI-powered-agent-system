"""
Unit tests for ProcurementService (Phase 3 + 4 integration).

Tests use mocked model clients and the existing SQLite database.
No API keys, internet access, or running Ollama server required.
"""

import os
import sys
import unittest
from unittest.mock import MagicMock

# Add project root to path
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)

from tests.db_helper import insert_rfq, cleanup_test_records
from agents.main_agent import MainProcurementAgent
from agents.model_clients import GeminiClient, OllamaClient
from agents.rfq_workflow import RFQWorkflow
from agents.supplier_agent import SupplierAgent
from db.catalogue import CatalogueDB
from services.price_memory import PriceMemoryService
from services.procurement_service import ProcurementService


def make_mock_ollama(response_text="Qwen formatted explanation"):
    mock = MagicMock(spec=OllamaClient)
    mock.generate.return_value = response_text
    return mock


def make_mock_gemini(json_text):
    mock = MagicMock(spec=GeminiClient)
    mock.generate_text.return_value = json_text
    return mock


def make_supplier_agents(mock_ollama, catalogue_db):
    agents = {}
    for sid in ["S1", "S2", "S3", "S4", "S5", "S6"]:
        agents[sid] = SupplierAgent(sid, mock_ollama, catalogue_db)
    return agents


class TestProcurementService(unittest.TestCase):
    """Tests for the full procurement workflow."""

    def setUp(self):
        self.mock_ollama = make_mock_ollama()
        self.catalogue_db = CatalogueDB()
        self.agents = make_supplier_agents(self.mock_ollama, self.catalogue_db)
        self.mock_gemini = make_mock_gemini(
            '{"product": "plywood", "quantity": 100, "unit": "sheet", '
            '"grade": null, "deadline": null, "location": null}'
        )
        self.main_agent = MainProcurementAgent(self.mock_gemini)
        self.rfq_workflow = RFQWorkflow(
            self.main_agent, self.agents, self.catalogue_db
        )
        self.service = ProcurementService(
            self.main_agent, self.agents, self.catalogue_db, self.rfq_workflow
        )
        cleanup_test_records()

    def tearDown(self):
        cleanup_test_records()

    def _setup_rfq(self, rfq_id):
        """Insert parent RFQ record for FK constraints."""
        insert_rfq(rfq_id, raw_message="Test RFQ", product="plywood",
                   qty=100.0, unit="sheet")

    def test_run_full_workflow_ready_for_approval(self):
        """Full workflow returns ready_for_approval with complete data."""
        result = self.service.run_full_workflow(
            "I need 100 sheets of plywood"
        )
        self.assertEqual(result["status"], "ready_for_approval")
        self.assertIsNotNone(result["rfq_result"]["rfq_id"])
        self.assertEqual(result["rfq_result"]["suppliers_contacted"], 3)
        self.assertIsNotNone(result["recommendation"])
        self.assertIsNotNone(result["price_comparison"])

    def test_run_full_workflow_clarification_needed(self):
        """Ambiguous request returns clarification_needed."""
        self.mock_gemini.generate_text.return_value = (
            '{"product": "widget", "quantity": 10, "unit": "pcs", '
            '"grade": null, "deadline": null, "location": null}'
        )
        result = self.service.run_full_workflow("I need 10 widgets")
        self.assertEqual(result["status"], "clarification_needed")
        self.assertIsNone(result["recommendation"])

    def test_price_comparison_included_in_workflow(self):
        """Price comparison is included for each SKU in the workflow."""
        result = self.service.run_full_workflow(
            "I need 100 sheets of plywood"
        )
        sku = "PLY-COM-18MM"
        if sku in result["price_comparison"]:
            comp = result["price_comparison"][sku]
            self.assertIn("current_price", comp)
            self.assertIn("comparison", comp)
            self.assertIn("supplier_name", comp)

    def test_create_purchase_orders_from_recommendation(self):
        """Creates POs after manager approval from recommendation."""
        result = self.service.run_full_workflow(
            "I need 100 sheets of plywood"
        )
        rec = result["recommendation"]
        self.assertIsNotNone(rec)

        # Build approved lines from recommendation
        approved_lines = []
        for line in rec["lines"]:
            approved_lines.append({
                "supplier_id": line["supplier_id"],
                "sku": line["sku"],
                "qty": line["qty"],
                "unit_price": line["unit_price"],
                "total": line["total"],
            })
        for line in rec.get("split_lines", []):
            approved_lines.append({
                "supplier_id": line["supplier_id"],
                "sku": line["sku"],
                "qty": line["qty"],
                "unit_price": line["unit_price"],
                "total": line["total"],
            })

        rfq_id = result["rfq_result"]["rfq_id"]
        # Insert parent RFQ record for FK constraint
        insert_rfq(rfq_id, raw_message="Test", product="plywood",
                   qty=100.0, unit="sheet")

        pos = self.service.create_purchase_orders(rfq_id, approved_lines)
        self.assertGreaterEqual(len(pos), 1)
        for po in pos:
            self.assertEqual(po["rfq_id"], rfq_id)
            self.assertEqual(po["status"], "DRAFT")

    def test_approve_po_writes_price_history(self):
        """Approving a PO writes to price_history."""
        result = self.service.run_full_workflow(
            "I need 100 sheets of plywood"
        )
        rfq_id = result["rfq_result"]["rfq_id"]
        rec = result["recommendation"]

        approved_lines = []
        for line in rec["lines"]:
            approved_lines.append({
                "supplier_id": line["supplier_id"],
                "sku": line["sku"],
                "qty": line["qty"],
                "unit_price": line["unit_price"],
                "total": line["total"],
            })

        # Insert parent RFQ for FK constraint
        insert_rfq(rfq_id, raw_message="Test", product="plywood",
                   qty=100.0, unit="sheet")

        pos = self.service.create_purchase_orders(rfq_id, approved_lines)
        self.assertGreaterEqual(len(pos), 1)

        # Approve the first PO
        approved_po = self.service.approve_purchase_order(pos[0]["po_id"])
        self.assertEqual(approved_po["status"], "APPROVED")

        # Verify price_history was written
        pms = PriceMemoryService()
        sku = pos[0]["lines"][0]["sku"]
        supplier_id = pos[0]["supplier_id"]
        history = pms.get_last_purchase_price(supplier_id, sku)
        self.assertIsNotNone(history)

    def test_recommendation_has_reason(self):
        """Recommendation includes a plain-language reason."""
        result = self.service.run_full_workflow(
            "I need 100 sheets of plywood"
        )
        rec = result["recommendation"]
        self.assertIsNotNone(rec)
        self.assertIn("reason", rec)
        self.assertIsInstance(rec["reason"], str)
        self.assertGreater(len(rec["reason"]), 0)

    def test_shortage_options_included_when_applicable(self):
        """Shortage options are included when suppliers can't fulfil fully."""
        result = self.service.run_full_workflow(
            "I need 100 sheets of plywood"
        )
        self.assertIsInstance(result["shortage_options"], list)

    def test_workflow_does_not_auto_create_po(self):
        """run_full_workflow does not create POs or write price_history."""
        result = self.service.run_full_workflow(
            "I need 100 sheets of plywood"
        )
        pos = self.service.get_purchase_orders_by_rfq(
            result["rfq_result"]["rfq_id"]
        )
        self.assertEqual(len(pos), 0)

    def test_send_and_complete_po(self):
        """PO can be sent and completed after approval."""
        result = self.service.run_full_workflow(
            "I need 10 sheets of plywood"
        )
        rfq_id = result["rfq_result"]["rfq_id"]
        rec = result["recommendation"]

        approved_lines = []
        for line in rec["lines"]:
            approved_lines.append({
                "supplier_id": line["supplier_id"],
                "sku": line["sku"],
                "qty": line["qty"],
                "unit_price": line["unit_price"],
                "total": line["total"],
            })

        insert_rfq(rfq_id, raw_message="Test", product="plywood",
                   qty=10.0, unit="sheet")

        pos = self.service.create_purchase_orders(rfq_id, approved_lines)
        self.assertEqual(len(pos), 1)

        self.service.approve_purchase_order(pos[0]["po_id"])
        sent = self.service.send_purchase_order(pos[0]["po_id"])
        self.assertEqual(sent["status"], "SENT")

        completed = self.service.complete_purchase_order(pos[0]["po_id"])
        self.assertEqual(completed["status"], "COMPLETED")


if __name__ == "__main__":
    unittest.main()
