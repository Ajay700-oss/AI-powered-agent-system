"""
RFQ Workflow Orchestrator for the AI Procurement Agent.

Orchestrates the complete basic RFQ workflow:

Manager request
  → Main Agent parses requirements (Gemini)
  → Route to correct 3 supplier agents (deterministic category routing)
  → Supplier agents retrieve catalogue data (SQLite, isolation enforced)
  → Collect supplier quotations (FULL / PARTIAL / NO / errors)
  → Return structured quotation comparison to manager

Phase 3 scope: Basic RFQ workflow only.
Does NOT implement: price memory, ranking, split orders, PO generation, approval.
"""

import uuid
import logging
from typing import Any, Dict, List, Optional

from agents.main_agent import MainProcurementAgent
from agents.supplier_agent import SupplierAgent
from db.catalogue import CatalogueDB

logger = logging.getLogger(__name__)

# Category keyword mapping for deterministic routing (from AGENTS.md categories)
CATEGORY_KEYWORDS: Dict[int, List[str]] = {
    1: ["plywood", "timber", "wood", "sheet", "board"],
    2: ["steel", "metal", "tmt", "angle", "plate", "aluminum"],
    3: ["hinge", "screw", "lock", "handle", "bolt", "fitting"],
    4: ["varnish", "paint", "polish", "lacquer", "finish"],
    5: ["carton", "box", "packaging", "strapping", "bubble", "wrap", "tape", "bag"],
}

# Category name lookup
CATEGORY_NAMES: Dict[int, str] = {
    1: "Wood and timber",
    2: "Metal materials",
    3: "Hardware and fittings",
    4: "Finishing materials",
    5: "Packaging materials",
}

# Supplier assignments per category (from AGENTS.md Section 4)
# Each category has exactly 3 supplier agents.
CATEGORY_SUPPLIERS: Dict[int, List[str]] = {
    1: ["S1", "S3", "S5"],  # Wood and timber
    2: ["S2", "S4", "S6"],  # Metal materials
    3: ["S1", "S2", "S5"],  # Hardware and fittings
    4: ["S3", "S5", "S6"],  # Finishing materials
    5: ["S2", "S4", "S6"],  # Packaging materials
}


class RFQWorkflow:
    """Orchestrates the RFQ workflow from manager request to supplier quotations."""

    def __init__(
        self,
        main_agent: MainProcurementAgent,
        supplier_agents: Dict[str, SupplierAgent],
        catalogue_db: CatalogueDB,
    ):
        self.main_agent = main_agent
        self.supplier_agents = supplier_agents
        self.catalogue_db = catalogue_db

    def process_request(self, raw_message: str) -> Dict[str, Any]:
        """Process a complete RFQ request from the manager.

        Args:
            raw_message: Natural-language procurement request from manager.

        Returns:
            Structured RFQ result with parsed request, supplier responses,
            category info, and summary.
        """
        # Step 1: Parse requirements using Main Agent (Gemini)
        parsed = self.main_agent.parse_requirement(raw_message)

        # Step 2: Check for parse errors or missing product
        if parsed.get("parse_error") or not parsed.get("product"):
            return self._build_clarification_response(
                parsed, raw_message, "Could not understand what material you need."
            )

        product_name = str(parsed["product"]).strip()
        quantity = parsed.get("quantity")
        unit = parsed.get("unit")
        grade = parsed.get("grade")
        deadline = parsed.get("deadline")
        location = parsed.get("location")

        # Validate quantity
        if not quantity or quantity <= 0:
            return self._build_clarification_response(
                parsed, raw_message, "Please specify a valid quantity."
            )

        # Validate unit
        if not unit:
            return self._build_clarification_response(
                parsed, raw_message, "Please specify the unit of measurement (e.g., kg, sheets, pieces)."
            )

        # Step 3: Determine category from product name (deterministic)
        category_id = self._map_product_to_category(product_name)
        if category_id is None:
            return self._build_clarification_response(
                parsed, raw_message,
                f"Could not determine material category for '{product_name}'. "
                "Please specify the material type (e.g., plywood, steel, hinges)."
            )

        category_name = CATEGORY_NAMES[category_id]

        # Step 4: Get the 3 supplier agents for this category
        supplier_ids = CATEGORY_SUPPLIERS[category_id]

        # Step 5: Contact each supplier agent and collect quotations
        supplier_responses = []
        for sid in supplier_ids:
            agent = self.supplier_agents[sid]
            # Find matching product in this supplier's own catalogue
            matching_product = self._find_matching_product(
                agent, product_name, grade
            )
            if matching_product is None:
                # Supplier doesn't carry this product
                response = {
                    "supplier_id": sid,
                    "supplier_name": agent.name,
                    "sku": None,
                    "product_name": None,
                    "category": category_id,
                    "unit_price": None,
                    "total_price": None,
                    "qty_available": None,
                    "qty_offered": 0.0,
                    "unit": str(unit),
                    "delivery_days": None,
                    "quality_grade": None,
                    "can_fulfil": "NO",
                    "explanation": f"{agent.name} does not carry '{product_name}'.",
                    "error": None,
                }
            else:
                # Contact the supplier agent for a quotation
                try:
                    response = agent.respond_to_rfq(
                        sku=matching_product["sku"],
                        quantity=float(quantity),
                        unit=str(unit),
                    )
                    response["category"] = category_id
                    response["error"] = None
                except Exception as exc:
                    logger.error(f"Supplier agent {sid} error: {exc}")
                    response = {
                        "supplier_id": sid,
                        "supplier_name": agent.name,
                        "sku": matching_product.get("sku"),
                        "product_name": matching_product.get("product_name"),
                        "category": category_id,
                        "unit_price": None,
                        "total_price": None,
                        "qty_available": None,
                        "qty_offered": 0.0,
                        "unit": str(unit),
                        "delivery_days": None,
                        "quality_grade": matching_product.get("quality_grade"),
                        "can_fulfil": "NO",
                        "explanation": f"Supplier agent error: {exc}",
                        "error": str(exc),
                    }
            supplier_responses.append(response)

        # Step 6: Build structured RFQ result
        rfq_id = f"RFQ-{uuid.uuid4().hex[:8].upper()}"

        return {
            "rfq_id": rfq_id,
            "parsed_request": {
                "product": product_name,
                "quantity": quantity,
                "unit": unit,
                "grade": grade,
                "deadline": deadline,
                "location": location,
                "raw_message": raw_message,
            },
            "category_id": category_id,
            "category_name": category_name,
            "supplier_responses": supplier_responses,
            "suppliers_contacted": len(supplier_responses),
            "summary": self._build_summary(supplier_responses),
        }

    def _map_product_to_category(self, product_name: str) -> Optional[int]:
        """Deterministically map a product name to a category using keywords.

        Uses longest-keyword matching to avoid ambiguity.
        """
        product_lower = product_name.lower()
        best_match: Optional[int] = None
        best_match_len = 0

        for category_id, keywords in CATEGORY_KEYWORDS.items():
            for keyword in keywords:
                if keyword in product_lower and len(keyword) > best_match_len:
                    best_match = category_id
                    best_match_len = len(keyword)

        return best_match

    def _find_matching_product(
        self,
        agent: SupplierAgent,
        product_name: str,
        grade: Optional[str],
    ) -> Optional[Dict[str, Any]]:
        """Find a product in the supplier's own catalogue matching the product name.

        Isolation: searches only this supplier's catalogue (loaded via agent).
        Grade matching is applied when specified; otherwise first match wins.
        """
        catalogue = agent.get_catalogue()
        product_lower = product_name.lower()

        # First pass: product name contains the search term (with optional grade match)
        for product in catalogue:
            product_name_lower = str(product["product_name"]).lower()
            if product_lower in product_name_lower:
                if grade is None or str(product.get("quality_grade", "")).lower() == str(grade).lower():
                    return product

        # Second pass: first keyword match (e.g., "plywood" matches "Commercial Grade Plywood 18mm")
        first_word = product_lower.split()[0] if product_lower.split() else ""
        if first_word:
            for product in catalogue:
                product_name_lower = str(product["product_name"]).lower()
                if first_word in product_name_lower:
                    if grade is None or str(product.get("quality_grade", "")).lower() == str(grade).lower():
                        return product

        return None

    def _build_summary(self, responses: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Build a summary of supplier responses."""
        full = sum(1 for r in responses if r["can_fulfil"] == "FULL")
        partial = sum(1 for r in responses if r["can_fulfil"] == "PARTIAL")
        no = sum(1 for r in responses if r["can_fulfil"] == "NO")
        errors = sum(1 for r in responses if r.get("error"))

        return {
            "total_suppliers": len(responses),
            "can_fulfil_full": full,
            "can_fulfil_partial": partial,
            "cannot_fulfil": no,
            "errors": errors,
        }

    def _build_clarification_response(
        self,
        parsed: Dict[str, Any],
        raw_message: str,
        reason: str,
    ) -> Dict[str, Any]:
        """Build a response asking the manager for clarification.

        Never guesses — always asks when product, quantity, unit, or category
        cannot be determined safely.
        """
        return {
            "rfq_id": None,
            "status": "clarification_needed",
            "reason": reason,
            "parsed_request": parsed,
            "raw_message": raw_message,
            "supplier_responses": [],
            "suppliers_contacted": 0,
            "summary": {
                "total_suppliers": 0,
                "can_fulfil_full": 0,
                "can_fulfil_partial": 0,
                "cannot_fulfil": 0,
                "errors": 0,
            },
        }
