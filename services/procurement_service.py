"""
Procurement Service for the AI Procurement Agent.

Orchestrates Phase 3 (RFQ workflow) + Phase 4 (price memory, shortage
handling, PO generation, manager approval) into a complete purchasing flow.

Manager request
  → Main Agent parses requirements (Gemini)
  → Route to correct 3 supplier agents
  → Collect quotations
  → Apply price memory (compare vs historical prices)
  → Handle shortages (split-order options if needed)
  → Present recommendation with reasons
  → Manager approves or rejects
  → Generate PO(s) after approval
  → Write price_history after PO confirmation
"""

import logging
from typing import Any, Dict, List, Optional

from agents.main_agent import MainProcurementAgent
from agents.rfq_workflow import RFQWorkflow
from agents.supplier_agent import SupplierAgent
from db.catalogue import CatalogueDB
from services.price_memory import PriceMemoryService
from services.purchase_order_service import PurchaseOrderService
from services.shortage_handler import ShortageHandler

logger = logging.getLogger(__name__)


class ProcurementService:
    """Full procurement orchestration: RFQ → comparison → recommendation → PO."""

    def __init__(
        self,
        main_agent: MainProcurementAgent,
        supplier_agents: Dict[str, SupplierAgent],
        catalogue_db: CatalogueDB,
        rfq_workflow: Optional[RFQWorkflow] = None,
    ):
        self.main_agent = main_agent
        self.supplier_agents = supplier_agents
        self.catalogue_db = catalogue_db
        self.rfq_workflow = rfq_workflow or RFQWorkflow(
            main_agent, supplier_agents, catalogue_db
        )
        self.price_memory = PriceMemoryService()
        self.shortage_handler = ShortageHandler(catalogue_db)
        self.po_service = PurchaseOrderService()

    def run_full_workflow(
        self, raw_message: str
    ) -> Dict[str, Any]:
        """Run the complete procurement workflow from manager request.

        Returns a dict with:
          - rfq_result: Phase 3 output (parsed request, supplier responses)
          - price_comparison: Price memory comparisons per SKU
          - shortage_options: Split-order options if shortages exist
          - recommendation: Recommended purchase option(s)
          - status: One of "clarification_needed", "ready_for_approval",
            "purchase_orders_created"

        Does NOT create POs or write price_history — those require explicit
        manager approval via create_purchase_orders() and approve_po().
        """
        # Phase 3: Run RFQ workflow
        rfq_result = self.rfq_workflow.process_request(raw_message)

        if rfq_result.get("status") == "clarification_needed":
            return {
                "status": "clarification_needed",
                "rfq_result": rfq_result,
                "price_comparison": {},
                "shortage_options": [],
                "recommendation": None,
                "message": rfq_result.get("reason", "Clarification needed."),
            }

        rfq_id = rfq_result["rfq_id"]
        responses = rfq_result["supplier_responses"]
        required_qty = float(rfq_result["parsed_request"]["quantity"])

        # Phase 4 Step 1: Price memory comparison
        price_comparison: Dict[str, Any] = {}
        for response in responses:
            if response.get("error") or response["can_fulfil"] == "NO":
                continue
            sku = response.get("sku")
            supplier_id = response["supplier_id"]
            unit_price = float(response["unit_price"])
            comparison = self.price_memory.compare_quote_to_history(
                current_price=unit_price, supplier_id=supplier_id, sku=sku
            )
            price_comparison[sku] = {
                "supplier_id": supplier_id,
                "supplier_name": response["supplier_name"],
                "current_price": unit_price,
                "comparison": comparison,
            }

        # Phase 4 Step 2: Shortage handling
        shortage_options: List[Dict[str, Any]] = []
        shortages = self.shortage_handler.detect_shortages(
            responses, required_qty
        )
        if shortages:
            shortage_options = self.shortage_handler.calculate_split_options(
                shortages, responses, required_qty
            )

        # Phase 4 Step 3: Build recommendation
        recommendation = self._build_recommendation(
            responses, price_comparison, shortage_options, required_qty
        )

        return {
            "status": "ready_for_approval",
            "rfq_result": rfq_result,
            "price_comparison": price_comparison,
            "shortage_options": shortage_options,
            "recommendation": recommendation,
            "message": (
                "RFQ complete. Review recommendation and approve to create Purchase Order(s)."
            ),
        }

    def _build_recommendation(
        self,
        responses: List[Dict[str, Any]],
        price_comparison: Dict[str, Any],
        shortage_options: List[Dict[str, Any]],
        required_qty: float,
    ) -> Optional[Dict[str, Any]]:
        """Build a purchasing recommendation from supplier responses.

        Deterministic logic — no LLM involvement in the decision.
        Selects the best option based on:
          1. Can fulfil full quantity (preferred)
          2. Lowest total price
          3. Fastest delivery
          4. Highest supplier reliability

        Returns None if no supplier can supply anything.
        """
        viable = [
            r
            for r in responses
            if not r.get("error")
            and r["can_fulfil"] in ("FULL", "PARTIAL")
            and r["unit_price"] is not None
        ]

        if not viable:
            return None

        # Sort: FULL first, then by total_price ascending, then delivery_days
        viable.sort(
            key=lambda r: (
                0 if r["can_fulfil"] == "FULL" else 1,
                float(r["total_price"]),
                int(r.get("delivery_days", 999)),
            )
        )

        best = viable[0]

        # Check price memory for context
        sku = best.get("sku")
        comparison = price_comparison.get(sku, {}) if sku else {}
        price_trend = comparison.get("comparison", {}).get(
            "price_trend", "no_history"
        )
        delta_percent = comparison.get("comparison", {}).get("delta_percent")

        # Build recommended line items
        recommended_lines: List[Dict[str, Any]] = []
        remaining_qty = required_qty

        if best["can_fulfil"] == "FULL":
            recommended_lines.append(
                {
                    "supplier_id": best["supplier_id"],
                    "supplier_name": best["supplier_name"],
                    "sku": best["sku"],
                    "product_name": best["product_name"],
                    "qty": best["qty_offered"],
                    "unit_price": float(best["unit_price"]),
                    "total": float(best["total_price"]),
                    "delivery_days": best["delivery_days"],
                    "can_fulfil": "FULL",
                }
            )
            remaining_qty = 0
        else:
            # PARTIAL — take what we can, note shortage
            recommended_lines.append(
                {
                    "supplier_id": best["supplier_id"],
                    "supplier_name": best["supplier_name"],
                    "sku": best["sku"],
                    "product_name": best["product_name"],
                    "qty": float(best["qty_offered"]),
                    "unit_price": float(best["unit_price"]),
                    "total": float(best["total_price"]),
                    "delivery_days": best["delivery_days"],
                    "can_fulfil": "PARTIAL",
                }
            )
            remaining_qty -= float(best["qty_offered"])

        # If there's remaining shortage, check if split options can cover it
        split_lines: List[Dict[str, Any]] = []
        if remaining_qty > 0 and shortage_options:
            coverable = [
                o
                for o in shortage_options
                if o["covers_full_quantity"] and o["suppliers"]
            ]
            if coverable:
                cheapest_split = coverable[0]
                for sl in cheapest_split["suppliers"]:
                    split_lines.append(
                        {
                            "supplier_id": sl["supplier_id"],
                            "supplier_name": sl["supplier_name"],
                            "sku": sku,
                            "product_name": best.get("product_name"),
                            "qty": sl["qty_to_order"],
                            "unit_price": sl["unit_price"],
                            "total": sl["line_cost"],
                            "delivery_days": sl["delivery_days"],
                            "can_fulfil": "SPLIT_PART",
                        }
                    )
                remaining_qty = 0

        total_cost = sum(l["total"] for l in recommended_lines + split_lines)

        return {
            "recommended_supplier": best["supplier_id"],
            "recommended_supplier_name": best["supplier_name"],
            "sku": best.get("sku"),
            "product_name": best.get("product_name"),
            "required_qty": required_qty,
            "total_cost": round(total_cost, 2),
            "price_trend": price_trend,
            "price_delta_percent": delta_percent,
            "lines": recommended_lines,
            "split_lines": split_lines,
            "shortage_options": shortage_options,
            "reason": self._generate_recommendation_reason(
                best, comparison, shortage_options
            ),
        }

    def _generate_recommendation_reason(
        self,
        best: Dict[str, Any],
        comparison: Dict[str, Any],
        shortage_options: List[Dict[str, Any]],
    ) -> str:
        """Generate a plain-language explanation for the recommendation."""
        parts: List[str] = []

        if best["can_fulfil"] == "FULL":
            parts.append(
                f"{best['supplier_name']} can fulfil the full quantity "
                f"({best['qty_offered']} {best['unit']}) at "
                f"₹{best['unit_price']}/{best['unit']}."
            )
        else:
            parts.append(
                f"{best['supplier_name']} can only supply "
                f"{best['qty_offered']} {best['unit']} (partial)."
            )

        comp = comparison.get("comparison", {}) if comparison else {}
        if comp.get("has_history"):
            trend = comp.get("price_trend", "no_history")
            delta = comp.get("delta_percent", 0)
            if trend == "increased":
                parts.append(
                    f"Price is {abs(delta):.1f}% higher than your last "
                    f"purchase (₹{comp.get('last_price', 0)})."
                )
            elif trend == "decreased":
                parts.append(
                    f"Price is {abs(delta):.1f}% lower than your last "
                    f"purchase (₹{comp.get('last_price', 0)})."
                )
            else:
                parts.append(
                    f"Price is the same as your last purchase "
                    f"(₹{comp.get('last_price', 0)})."
                )
        else:
            parts.append("No previous purchase history for this item.")

        if shortage_options and any(
            o["covers_full_quantity"] for o in shortage_options
        ):
            parts.append(
                "Split-order options available to cover full quantity "
                "from alternative suppliers."
            )

        return " ".join(parts)

    def create_purchase_orders(
        self, rfq_id: str, approved_lines: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """Create Purchase Order(s) after manager approval.

        Groups approved line items by supplier and creates one PO per
        supplier. All POs share the same rfq_id.

        Args:
            rfq_id: The RFQ this purchase belongs to.
            approved_lines: List of dicts with supplier_id, sku, qty,
                unit_price, total.

        Returns:
            A list of PO dicts (one per supplier), all in DRAFT status.
        """
        return self.po_service.create_pos_for_recommendation(rfq_id, approved_lines)

    def approve_purchase_order(self, po_id: str) -> Dict[str, Any]:
        """Approve a Purchase Order and write to price_history.

        This is the critical step: price_history is written HERE (after
        PO confirmation), not at quote time or on delivery.

        Args:
            po_id: The PO to approve.

        Returns:
            The updated PO dict (status APPROVED).
        """
        return self.po_service.approve_po(po_id)

    def send_purchase_order(self, po_id: str) -> Dict[str, Any]:
        """Mark a PO as SENT to the supplier."""
        return self.po_service.send_po(po_id)

    def complete_purchase_order(self, po_id: str) -> Dict[str, Any]:
        """Mark a PO as COMPLETED (delivery received)."""
        return self.po_service.complete_po(po_id)

    def get_purchase_orders_by_rfq(self, rfq_id: str) -> List[Dict[str, Any]]:
        """Get all POs for an RFQ."""
        return self.po_service.get_pos_by_rfq(rfq_id)
