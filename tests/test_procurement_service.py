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

    def test_recommended_lines_have_unit(self):
        """Recommended line items include the correct unit field."""
        result = self.service.run_full_workflow(
            "I need 100 sheets of plywood"
        )
        rec = result["recommendation"]
        self.assertIsNotNone(rec)
        for line in rec["lines"]:
            self.assertIn("unit", line, f"Line missing 'unit': {line}")
            self.assertEqual(line["unit"], "sheet")

    def test_split_lines_have_unit(self):
        """Split line items include the correct unit field."""
        # Build a scenario where best supplier is PARTIAL, triggering split lines
        mock_ollama = make_mock_ollama()
        catalogue_db = CatalogueDB()
        agents = make_supplier_agents(mock_ollama, catalogue_db)
        mock_gemini = make_mock_gemini(
            '{"product": "plywood", "quantity": 100, "unit": "sheet", '
            '"grade": null, "deadline": null, "location": null}'
        )
        main_agent = MainProcurementAgent(mock_gemini)
        rfq_workflow = RFQWorkflow(main_agent, agents, catalogue_db)
        service = ProcurementService(main_agent, agents, catalogue_db, rfq_workflow)

        result = service.run_full_workflow("I need 100 sheets of plywood")
        rec = result["recommendation"]
        self.assertIsNotNone(rec)

        for line in rec.get("split_lines", []):
            self.assertIn("unit", line, f"Split line missing 'unit': {line}")
            self.assertEqual(line["unit"], "sheet")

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
        self.mock_gemini.generate_text.return_value = (
            '{"product": "hinges", "quantity": 10, "unit": "pcs", '
            '"grade": null, "deadline": null, "location": null}'
        )
        result = self.service.run_full_workflow("I need 10 hinges")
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

        insert_rfq(rfq_id, raw_message="Test", product="hinges",
                   qty=10.0, unit="pcs")

        pos = self.service.create_purchase_orders(rfq_id, approved_lines)
        self.assertEqual(len(pos), 1)

        self.service.approve_purchase_order(pos[0]["po_id"])
        sent = self.service.send_purchase_order(pos[0]["po_id"])
        self.assertEqual(sent["status"], "SENT")

        completed = self.service.complete_purchase_order(pos[0]["po_id"])
        self.assertEqual(completed["status"], "COMPLETED")

    # ---- Split-purchase recommendation tests ----

    def test_cheaper_split_beats_full_supplier(self):
        """Split (S3+S1) beats FULL supplier (S1 alone) for 150 sheets plywood.

        S1 alone: 150 × ₹1,650 = ₹247,500
        Split: S3 (60 × ₹1,580) + S1 (90 × ₹1,650) = ₹94,800 + ₹148,500 = ₹243,300
        Split saves ₹4,200.
        """
        self.mock_gemini.generate_text.return_value = (
            '{"product": "plywood", "quantity": 150, "unit": "sheet", '
            '"grade": null, "deadline": null, "location": null}'
        )
        result = self.service.run_full_workflow("I need 150 sheets of plywood")
        self.assertEqual(result["status"], "ready_for_approval")
        rec = result["recommendation"]
        self.assertIsNotNone(rec)
        # Split should be chosen: cheaper than S1 alone
        self.assertEqual(rec["total_cost"], 243300.0)
        self.assertEqual(len(rec["lines"]), 2)
        self.assertEqual(len(rec["split_lines"]), 1)
        # S3 (partial supplier) should be the first line
        self.assertEqual(rec["lines"][0]["supplier_id"], "S3")
        self.assertEqual(rec["lines"][0]["supplier_name"], "Plywood & Finishing Co")
        self.assertEqual(rec["lines"][0]["qty"], 60.0)
        self.assertEqual(rec["lines"][0]["unit_price"], 1580.0)
        self.assertEqual(rec["lines"][0]["total"], 94800.0)
        self.assertEqual(rec["lines"][0]["can_fulfil"], "PARTIAL")
        # S1 should be the split line
        self.assertEqual(rec["split_lines"][0]["supplier_id"], "S1")
        self.assertEqual(rec["split_lines"][0]["supplier_name"], "ABC Timber Works")
        self.assertEqual(rec["split_lines"][0]["qty"], 90.0)
        self.assertEqual(rec["split_lines"][0]["unit_price"], 1650.0)
        self.assertEqual(rec["split_lines"][0]["total"], 148500.0)
        self.assertEqual(rec["split_lines"][0]["can_fulfil"], "SPLIT_PART")
        # Verify units are present
        self.assertEqual(rec["lines"][0]["unit"], "sheet")
        self.assertEqual(rec["split_lines"][0]["unit"], "sheet")

    def test_full_supplier_beats_split_when_cheaper(self):
        """FULL supplier beats split when FULL is cheaper.

        100 hinges: S1 (500 @ ₹45) = ₹4,500 FULL. No split can be cheaper.
        """
        self.mock_gemini.generate_text.return_value = (
            '{"product": "hinges", "quantity": 100, "unit": "pcs", '
            '"grade": null, "deadline": null, "location": null}'
        )
        result = self.service.run_full_workflow("I need 100 hinges")
        rec = result["recommendation"]
        self.assertIsNotNone(rec)
        # S1 alone should be chosen (cheapest FULL supplier)
        self.assertEqual(rec["recommended_supplier_id"], "S1")
        self.assertEqual(len(rec["lines"]), 1)
        self.assertEqual(len(rec["split_lines"]), 0)
        self.assertEqual(rec["lines"][0]["supplier_id"], "S1")
        self.assertEqual(rec["lines"][0]["qty"], 100.0)
        self.assertEqual(rec["lines"][0]["unit_price"], 45.0)
        self.assertEqual(rec["lines"][0]["total"], 4500.0)
        self.assertEqual(rec["total_cost"], 4500.0)
        self.assertEqual(rec["lines"][0]["can_fulfil"], "FULL")

    def test_split_cannot_cover_full_quantity(self):
        """Split option that cannot cover full quantity is not recommended."""
        # HRD-LOCK-MORT: only S1 has it (80 @ ₹350). Request 100 → S1 PARTIAL,
        # no alternative supplier exists → no coverable split.
        self.mock_gemini.generate_text.return_value = (
            '{"product": "mortise lock", "quantity": 100, "unit": "pcs", '
            '"grade": null, "deadline": null, "location": null}'
        )
        result = self.service.run_full_workflow("I need 100 mortise locks")
        rec = result["recommendation"]
        self.assertIsNotNone(rec)
        # S1 can only supply 80, no alternative → PARTIAL, no split cover
        self.assertEqual(rec["recommended_supplier_id"], "S1")
        self.assertEqual(rec["lines"][0]["supplier_id"], "S1")
        self.assertEqual(rec["lines"][0]["qty"], 80.0)
        self.assertEqual(rec["lines"][0]["can_fulfil"], "PARTIAL")
        self.assertEqual(len(rec["split_lines"]), 0)

    def test_split_respects_stock_limits(self):
        """Split allocation does not exceed any supplier's available stock."""
        # PLY-COM-18MM: S3 has 60, S1 has 400. Request 200 sheets.
        # S3 PARTIAL (60), S1 FULL (400 ≥ 200). S1 is FULL and cheaper
        # than split (S3+S1 would be 60×1580 + 140×1650 = ₹133,800 vs
        # S1 alone 200×1650 = ₹330,000... wait S1 alone is MORE expensive).
        # Actually S3+S1: 60×1580 + 140×1650 = 94,800 + 231,000 = ₹325,800
        # vs S1 alone: 200×1650 = ₹330,000. Split is cheaper!
        self.mock_gemini.generate_text.return_value = (
            '{"product": "plywood", "quantity": 200, "unit": "sheet", '
            '"grade": null, "deadline": null, "location": null}'
        )
        result = self.service.run_full_workflow("I need 200 sheets of plywood")
        rec = result["recommendation"]
        self.assertIsNotNone(rec)
        # Split should be chosen: S3 (60 @ ₹1,580) + S1 (140 @ ₹1,650)
        self.assertEqual(rec["total_cost"], 325800.0)
        self.assertEqual(len(rec["lines"]), 2)
        # S3 (partial supplier) first
        self.assertEqual(rec["lines"][0]["supplier_id"], "S3")
        self.assertEqual(rec["lines"][0]["qty"], 60.0)
        self.assertEqual(rec["lines"][0]["total"], 94800.0)
        # S1 split line
        self.assertEqual(rec["split_lines"][0]["supplier_id"], "S1")
        self.assertEqual(rec["split_lines"][0]["qty"], 140.0)
        self.assertEqual(rec["split_lines"][0]["total"], 231000.0)
        # Verify no supplier exceeds stock
        self.assertLessEqual(rec["lines"][0]["qty"], 60.0)  # S3 has only 60
        self.assertLessEqual(rec["split_lines"][0]["qty"], 400.0)  # S1 has 400

    # ---- RFQ Persistence Tests ----

    def test_save_and_get_rfq(self):
        """RFQ and its quotes are saved and can be retrieved."""
        result = self.service.run_full_workflow(
            "I need 100 sheets of plywood"
        )
        self.assertEqual(result["status"], "ready_for_approval")

        rfq_id = result["rfq_result"]["rfq_id"]
        saved_id = self.service.save_rfq(result["rfq_result"])
        self.assertEqual(saved_id, rfq_id)

        # Retrieve the saved RFQ
        retrieved = self.service.get_rfq(rfq_id)
        self.assertIsNotNone(retrieved)
        self.assertEqual(retrieved["rfq_id"], rfq_id)
        self.assertEqual(retrieved["product"], "plywood")
        self.assertEqual(float(retrieved["qty"]), 100.0)
        self.assertEqual(retrieved["unit"], "sheet")
        self.assertEqual(retrieved["status"], "quoted")

        # Quotes should be saved
        self.assertIn("quotes", retrieved)
        self.assertGreater(len(retrieved["quotes"]), 0)
        for q in retrieved["quotes"]:
            self.assertIn("supplier_id", q)
            self.assertIn("sku", q)
            self.assertIn("unit_price", q)

    def test_get_all_rfqs(self):
        """Multiple RFQs can be retrieved."""
        # Save two RFQs
        result1 = self.service.run_full_workflow(
            "I need 100 sheets of plywood"
        )
        self.service.save_rfq(result1["rfq_result"])

        self.mock_gemini.generate_text.return_value = (
            '{"product": "hinges", "quantity": 50, "unit": "pcs", '
            '"grade": null, "deadline": null, "location": null}'
        )
        result2 = self.service.run_full_workflow("I need 50 hinges")
        self.service.save_rfq(result2["rfq_result"])

        all_rfqs = self.service.get_all_rfqs()
        self.assertGreaterEqual(len(all_rfqs), 2)

        rfq_ids = {r["rfq_id"] for r in all_rfqs}
        self.assertIn(result1["rfq_id"], rfq_ids)
        self.assertIn(result2["rfq_id"], rfq_ids)

    def test_approve_recommendation_creates_pos(self):
        """Approving an RFQ creates Purchase Orders."""
        result = self.service.run_full_workflow(
            "I need 100 sheets of plywood"
        )
        self.assertEqual(result["status"], "ready_for_approval")
        rfq_id = result["rfq_result"]["rfq_id"]

        # Save the RFQ first
        self.service.save_rfq(result["rfq_result"])

        # Approve
        approval_result = self.service.approve_recommendation(rfq_id)
        self.assertEqual(approval_result["status"], "approved")
        self.assertGreaterEqual(len(approval_result["purchase_orders"]), 1)

        # Verify POs exist
        pos = self.service.get_purchase_orders_by_rfq(rfq_id)
        self.assertGreaterEqual(len(pos), 1)
        for po in pos:
            self.assertEqual(po["status"], "DRAFT")  # POs start as DRAFT

    def test_reject_recommendation_does_not_create_pos(self):
        """Rejecting an RFQ does not create any POs."""
        result = self.service.run_full_workflow(
            "I need 100 sheets of plywood"
        )
        self.assertEqual(result["status"], "ready_for_approval")
        rfq_id = result["rfq_result"]["rfq_id"]

        # Save the RFQ first
        self.service.save_rfq(result["rfq_result"])

        # Reject
        rejection_result = self.service.reject_recommendation(rfq_id)
        self.assertEqual(rejection_result["status"], "rejected")

        # No POs should exist
        pos = self.service.get_purchase_orders_by_rfq(rfq_id)
        self.assertEqual(len(pos), 0)

        # RFQ status should be rejected
        rfq = self.service.get_rfq(rfq_id)
        self.assertEqual(rfq["status"], "rejected")


if __name__ == "__main__":
    unittest.main()
