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
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from agents.main_agent import MainProcurementAgent
from agents.rfq_workflow import RFQWorkflow
from agents.supplier_agent import SupplierAgent
from db.catalogue import CatalogueDB
from services.price_memory import PriceMemoryService
from services.purchase_order_service import PurchaseOrderService
from services.shortage_handler import ShortageHandler

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "procurement.db"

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
        self.db_path = DB_PATH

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
          1. Lowest total cost
          2. Fewest suppliers (simpler purchasing)
          3. Fastest delivery

        Considers both single-supplier full-fill options and split-purchase
        options where multiple suppliers combine to cover the full quantity.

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

        # Build candidate options
        candidates: List[Dict[str, Any]] = []

        # Option 1: Single FULL supplier (cheapest FULL supplier)
        full_suppliers = [
            r for r in viable if r["can_fulfil"] == "FULL"
        ]
        if full_suppliers:
            full_suppliers.sort(
                key=lambda r: (
                    float(r["total_price"]),
                    int(r.get("delivery_days", 999)),
                )
            )
            best_full = full_suppliers[0]
            candidates.append({
                "type": "single",
                "supplier_count": 1,
                "lines": [{
                    "supplier_id": best_full["supplier_id"],
                    "supplier_name": best_full["supplier_name"],
                    "sku": best_full["sku"],
                    "product_name": best_full["product_name"],
                    "qty": best_full["qty_offered"],
                    "unit_price": float(best_full["unit_price"]),
                    "total": float(best_full["total_price"]),
                    "delivery_days": best_full["delivery_days"],
                    "can_fulfil": "FULL",
                    "unit": best_full["unit"],
                }],
                "total_cost": round(float(best_full["total_price"]), 2),
                "max_delivery_days": best_full["delivery_days"],
            })

        # Option 2: Split options from shortage handling
        for opt in shortage_options:
            if not opt["covers_full_quantity"]:
                continue

            shortage_supplier_id = opt["shortage_supplier_id"]
            shortage_supplier_name = opt["shortage_supplier_name"]
            sku = opt["sku"]

            # Find the shortage supplier's response
            shortage_response = next(
                (r for r in responses if r["supplier_id"] == shortage_supplier_id),
                None,
            )
            if not shortage_response or shortage_response["can_fulfil"] != "PARTIAL":
                continue

            shortage_qty_offered = float(shortage_response["qty_offered"])
            shortage_unit_price = float(shortage_response["unit_price"])
            shortage_total = round(shortage_qty_offered * shortage_unit_price, 2)

            # Alternative suppliers from the split option
            split_lines = []
            split_total = 0.0
            max_delivery = int(shortage_response["delivery_days"])

            for sl in opt["suppliers"]:
                split_lines.append({
                    "supplier_id": sl["supplier_id"],
                    "supplier_name": sl["supplier_name"],
                    "sku": sku,
                    "product_name": shortage_response.get("product_name"),
                    "qty": sl["qty_to_order"],
                    "unit_price": sl["unit_price"],
                    "total": sl["line_cost"],
                    "delivery_days": sl["delivery_days"],
                    "can_fulfil": "SPLIT_PART",
                    "unit": sl["unit"],
                })
                split_total += float(sl["line_cost"])
                max_delivery = max(max_delivery, sl["delivery_days"])

            total_cost = round(shortage_total + split_total, 2)

            candidates.append({
                "type": "split",
                "supplier_count": 1 + len(split_lines),
                "lines": [
                    {
                        "supplier_id": shortage_supplier_id,
                        "supplier_name": shortage_supplier_name,
                        "sku": sku,
                        "product_name": shortage_response.get("product_name"),
                        "qty": shortage_qty_offered,
                        "unit_price": shortage_unit_price,
                        "total": shortage_total,
                        "delivery_days": int(shortage_response["delivery_days"]),
                        "can_fulfil": "PARTIAL",
                        "unit": shortage_response["unit"],
                    }
                ] + split_lines,
                "total_cost": total_cost,
                "max_delivery_days": max_delivery,
            })

        if not candidates:
            # No split option covers the full quantity.
            # Fall back to the best single supplier (even if PARTIAL).
            best_single = viable[0]
            # Build a candidate-like dict for reason generation
            best_single_candidate = {
                "supplier_count": 1,
                "lines": [{
                    "supplier_id": best_single["supplier_id"],
                    "supplier_name": best_single["supplier_name"],
                    "sku": best_single["sku"],
                    "product_name": best_single["product_name"],
                    "qty": best_single["qty_offered"],
                    "unit_price": float(best_single["unit_price"]),
                    "total": float(best_single["total_price"]),
                    "delivery_days": best_single["delivery_days"],
                    "can_fulfil": best_single["can_fulfil"],
                    "unit": best_single["unit"],
                }]
            }
            return {
                "recommended_supplier": best_single["supplier_id"],
                "recommended_supplier_id": best_single["supplier_id"],
                "recommended_supplier_name": best_single["supplier_name"],
                "sku": best_single.get("sku"),
                "product_name": best_single.get("product_name"),
                "required_qty": required_qty,
                "total_cost": round(float(best_single["total_price"]), 2),
                "price_trend": "no_history",
                "price_delta_percent": None,
                "lines": best_single_candidate["lines"],
                "split_lines": [],
                "shortage_options": shortage_options,
                "reason": self._generate_recommendation_reason(
                    best_single_candidate, {}, shortage_options
                ),
            }

        # Select best candidate: lowest total cost, then fewest suppliers,
        # then fastest delivery
        candidates.sort(
            key=lambda c: (
                c["total_cost"],
                c["supplier_count"],
                c["max_delivery_days"],
            )
        )

        best = candidates[0]

        # Check price memory for context (use first line's SKU)
        sku = best["lines"][0]["sku"] if best["lines"] else None
        comparison = price_comparison.get(sku, {}) if sku else {}
        price_trend = comparison.get("comparison", {}).get(
            "price_trend", "no_history"
        )
        delta_percent = comparison.get("comparison", {}).get("delta_percent")

        return {
            "recommended_supplier": best["lines"][0]["supplier_id"],
            "recommended_supplier_id": best["lines"][0]["supplier_id"],
            "recommended_supplier_name": best["lines"][0]["supplier_name"],
            "sku": sku,
            "product_name": best["lines"][0]["product_name"],
            "required_qty": required_qty,
            "total_cost": best["total_cost"],
            "price_trend": price_trend,
            "price_delta_percent": delta_percent,
            "lines": best["lines"],
            "split_lines": best["lines"][1:] if len(best["lines"]) > 1 else [],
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

        if best["supplier_count"] == 1:
            line = best["lines"][0]
            parts.append(
                f"{line['supplier_name']} can fulfil the full quantity "
                f"({line['qty']} {line['unit']}) at "
                f"₹{line['unit_price']}/{line['unit']}."
            )
        else:
            # Multiple suppliers (split)
            first_line = best["lines"][0]
            parts.append(
                f"{first_line['supplier_name']} can supply "
                f"{first_line['qty']} {first_line['unit']} "
                f"(partial). Additional suppliers cover the remainder."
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

        if best["supplier_count"] > 1:
            parts.append(
                f"Split across {best['supplier_count']} suppliers to cover "
                f"full quantity of {best['lines'][0]['qty']} "
                f"{best['lines'][0]['unit']}."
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

    # ------------------------------------------------------------------
    # RFQ Persistence (Phase 5)
    # ------------------------------------------------------------------

    def save_rfq(self, rfq_result: Dict[str, Any]) -> str:
        """Save an RFQ and its supplier quotations to the database.

        Args:
            rfq_result: The result dict from run_full_workflow().

        Returns:
            The rfq_id of the saved RFQ.
        """
        rfq_id = rfq_result["rfq_id"]
        parsed = rfq_result["parsed_request"]
        responses = rfq_result["supplier_responses"]
        recommendation = rfq_result.get("recommendation")

        with self._connect() as conn:
            conn.execute(
                """INSERT OR IGNORE INTO rfq
                   (rfq_id, created_at, raw_message, product, qty, unit,
                    grade, deadline, location, status, total_cost,
                    recommended_supplier_id, reason)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    rfq_id,
                    datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    parsed.get("raw_message", ""),
                    parsed.get("product", ""),
                    float(parsed.get("quantity", 0)),
                    str(parsed.get("unit", "")),
                    parsed.get("grade"),
                    parsed.get("deadline"),
                    parsed.get("location"),
                    "quoted",
                    float(recommendation["total_cost"]) if recommendation else 0.0,
                    recommendation.get("recommended_supplier_id") if recommendation else None,
                    recommendation.get("reason", "") if recommendation else "",
                ),
            )

            # Save each supplier quotation
            for resp in responses:
                if resp.get("error") or resp.get("can_fulfil") == "NO":
                    continue
                conn.execute(
                    """INSERT OR IGNORE INTO quote
                       (rfq_id, supplier_id, sku, unit_price, total_price,
                        qty_available, qty_offered, delivery_days,
                        can_fulfil, notes)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        rfq_id,
                        resp["supplier_id"],
                        resp.get("sku"),
                        float(resp.get("unit_price", 0)),
                        float(resp.get("total_price", 0)),
                        float(resp.get("qty_available", 0)),
                        float(resp.get("qty_offered", 0)),
                        int(resp.get("delivery_days", 0)),
                        resp.get("can_fulfil", ""),
                        resp.get("explanation", ""),
                    ),
                )

            conn.commit()

        return rfq_id

    def get_rfq(self, rfq_id: str) -> Optional[Dict[str, Any]]:
        """Retrieve a complete RFQ with its quotations and POs.

        Args:
            rfq_id: The RFQ identifier.

        Returns:
            A dict with rfq details, quotations, POs, and recommendation,
            or None if not found.
        """
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM rfq WHERE rfq_id = ?", (rfq_id,)
            ).fetchone()
            if not row:
                return None

            rfq = dict(row)

            # Get quotations
            quotes = conn.execute(
                "SELECT * FROM quote WHERE rfq_id = ? ORDER BY supplier_id",
                (rfq_id,),
            ).fetchall()
            rfq["quotes"] = [dict(q) for q in quotes]

            # Get POs
            pos = self.po_service.get_pos_by_rfq(rfq_id)
            rfq["purchase_orders"] = pos

            return rfq

    def get_all_rfqs(self) -> List[Dict[str, Any]]:
        """Retrieve all RFQs ordered by creation date (newest first)."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM rfq ORDER BY created_at DESC"
            ).fetchall()
            return [dict(r) for r in rows]

    def approve_recommendation(self, rfq_id: str) -> Dict[str, Any]:
        """Approve an RFQ recommendation and create Purchase Orders.

        Args:
            rfq_id: The RFQ identifier.

        Returns:
            A dict with the created POs and status.

        Raises:
            ValueError: If the RFQ is not found or already approved/rejected.
        """
        rfq = self.get_rfq(rfq_id)
        if not rfq:
            raise ValueError(f"RFQ {rfq_id} not found.")

        if rfq["status"] != "quoted":
            raise ValueError(
                f"RFQ {rfq_id} is already in status '{rfq['status']}'. "
                f"Cannot approve."
            )

        recommendation = None
        # Reconstruct recommendation from stored data
        # We need to rebuild the recommendation lines from the quotes
        quotes = rfq.get("quotes", [])
        if not quotes:
            raise ValueError(f"RFQ {rfq_id} has no quotations to approve.")

        # Build approved lines from quotes
        approved_lines = []
        for q in quotes:
            if q["can_fulfil"] in ("FULL", "PARTIAL"):
                approved_lines.append({
                    "supplier_id": q["supplier_id"],
                    "sku": q["sku"],
                    "qty": float(q["qty_offered"]),
                    "unit_price": float(q["unit_price"]),
                    "total": float(q["total_price"]),
                })

        # Create POs
        pos = self.create_purchase_orders(rfq_id, approved_lines)

        # Mark RFQ as approved
        with self._connect() as conn:
            conn.execute(
                "UPDATE rfq SET status = 'approved' WHERE rfq_id = ?",
                (rfq_id,),
            )
            conn.commit()

        return {
            "rfq_id": rfq_id,
            "status": "approved",
            "purchase_orders": pos,
            "message": f"RFQ {rfq_id} approved. {len(pos)} PO(s) created.",
        }

    def reject_recommendation(self, rfq_id: str) -> Dict[str, Any]:
        """Reject an RFQ recommendation without creating any POs.

        Args:
            rfq_id: The RFQ identifier.

        Returns:
            A dict with the rejection status.

        Raises:
            ValueError: If the RFQ is not found or already processed.
        """
        rfq = self.get_rfq(rfq_id)
        if not rfq:
            raise ValueError(f"RFQ {rfq_id} not found.")

        if rfq["status"] != "quoted":
            raise ValueError(
                f"RFQ {rfq_id} is already in status '{rfq['status']}'. "
                f"Cannot reject."
            )

        with self._connect() as conn:
            conn.execute(
                "UPDATE rfq SET status = 'rejected' WHERE rfq_id = ?",
                (rfq_id,),
            )
            conn.commit()

        return {
            "rfq_id": rfq_id,
            "status": "rejected",
            "message": f"RFQ {rfq_id} rejected. No purchase orders created.",
        }

    def _connect(self) -> sqlite3.Connection:
        """Get a database connection."""
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn
