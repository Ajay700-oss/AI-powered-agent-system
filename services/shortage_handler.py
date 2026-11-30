"""
Shortage Handler Service for the AI Procurement Agent.

Feature B — Partial Availability and Shortage Handling (AGENTS.md Section 9).

Responsibilities:
- Detect when a supplier cannot fulfil the complete requested quantity.
- Check other relevant suppliers for the gap.
- Calculate possible split-purchase options.
- Compare total cost, quantity, delivery time, and supplier reliability.
- Recommend a split purchase ONLY when beneficial or necessary.

All calculations use deterministic Python code — the LLM never does arithmetic.
"""

from typing import Any, Dict, List, Optional

from agents.supplier_agent import SupplierAgent
from db.catalogue import CatalogueDB


class ShortageHandler:
    """Handles supplier shortages and calculates split-purchase options."""

    def __init__(self, catalogue_db: CatalogueDB):
        self.catalogue_db = catalogue_db

    def detect_shortages(
        self, responses: List[Dict[str, Any]], required_qty: float
    ) -> List[Dict[str, Any]]:
        """Identify which suppliers cannot fulfil the full requested quantity.

        Args:
            responses: Supplier quotation responses from RFQWorkflow.
            required_qty: The total quantity the manager needs.

        Returns:
            A list of shortage dicts, one per supplier that cannot fulfil fully.
            Each dict contains supplier_id, supplier_name, sku, qty_available,
            qty_offered, shortage (required - available), can_fulfil status.
        """
        shortages: List[Dict[str, Any]] = []

        for response in responses:
            if response.get("error"):
                # Supplier error — treat as cannot fulfil
                shortages.append(
                    {
                        "supplier_id": response["supplier_id"],
                        "supplier_name": response["supplier_name"],
                        "sku": response.get("sku"),
                        "product_name": response.get("product_name"),
                        "qty_available": None,
                        "qty_offered": 0.0,
                        "shortage": required_qty,
                        "can_fulfil": "ERROR",
                        "reason": response.get("explanation", "Supplier error"),
                    }
                )
                continue

            if response["can_fulfil"] == "NO":
                shortages.append(
                    {
                        "supplier_id": response["supplier_id"],
                        "supplier_name": response["supplier_name"],
                        "sku": response.get("sku"),
                        "product_name": response.get("product_name"),
                        "qty_available": response.get("qty_available"),
                        "qty_offered": 0.0,
                        "shortage": required_qty,
                        "can_fulfil": "NO",
                        "reason": response.get("explanation", "Cannot supply"),
                    }
                )
            elif response["can_fulfil"] == "PARTIAL":
                shortages.append(
                    {
                        "supplier_id": response["supplier_id"],
                        "supplier_name": response["supplier_name"],
                        "sku": response.get("sku"),
                        "product_name": response.get("product_name"),
                        "qty_available": response.get("qty_available"),
                        "qty_offered": response.get("qty_offered", 0.0),
                        "shortage": required_qty - float(
                            response.get("qty_offered", 0.0)
                        ),
                        "can_fulfil": "PARTIAL",
                        "reason": response.get(
                            "explanation", "Partial availability"
                        ),
                    }
                )

        return shortages

    def calculate_split_options(
        self,
        shortages: List[Dict[str, Any]],
        all_responses: List[Dict[str, Any]],
        required_qty: float,
    ) -> List[Dict[str, Any]]:
        """Calculate possible split-purchase options for shortages.

        For each shortage, looks at other suppliers who CAN fulfil (partially
        or fully) the same SKU and builds split options.

        Only recommends a split when it is beneficial (lower total cost,
        faster delivery, or the only way to get the full quantity).

        Args:
            shortages: Output from detect_shortages().
            all_responses: All supplier responses from the RFQ.
            required_qty: Total quantity needed.

        Returns:
            A list of split option dicts, sorted by total cost (ascending).
            Each option includes supplier breakdown, total cost, max delivery
            time, and whether it covers the full required quantity.
        """
        # Index responses by (sku, supplier_id) for quick lookup
        response_index: Dict[str, Dict[str, Any]] = {}
        for r in all_responses:
            if r.get("sku") and r.get("can_fulfil") in ("FULL", "PARTIAL"):
                response_index[(r["sku"], r["supplier_id"])] = r

        split_options: List[Dict[str, Any]] = []

        for shortage in shortages:
            sku = shortage["sku"]
            if not sku:
                continue

            shortage_qty = shortage["shortage"]
            if shortage_qty <= 0:
                continue

            # Find other suppliers who can supply this SKU
            alternative_suppliers: List[Dict[str, Any]] = []
            for (s_sku, sid), response in response_index.items():
                if s_sku != sku:
                    continue
                if sid == shortage["supplier_id"]:
                    continue  # Don't use the same supplier that has the shortage
                alt_qty = float(response.get("qty_offered", 0.0))
                if alt_qty <= 0:
                    continue
                alternative_suppliers.append(
                    {
                        "supplier_id": sid,
                        "supplier_name": response["supplier_name"],
                        "unit_price": float(response["unit_price"]),
                        "qty_available": float(
                            response.get("qty_available", 0)
                        ),
                        "qty_offered": alt_qty,
                        "delivery_days": int(
                            response.get("delivery_days", 999)
                        ),
                        "reliability": self._get_supplier_reliability(sid),
                        "can_fulfil": response["can_fulfil"],
                        "unit": response["unit"],
                    }
                )

            if not alternative_suppliers:
                # No alternative — this shortage cannot be covered by a split
                split_options.append(
                    {
                        "shortage_supplier_id": shortage["supplier_id"],
                        "shortage_supplier_name": shortage["supplier_name"],
                        "sku": sku,
                        "shortage_qty": shortage_qty,
                        "coverable": False,
                        "reason": "No alternative supplier can cover this SKU",
                        "suppliers": [],
                        "total_cost": None,
                        "max_delivery_days": None,
                        "covers_full_quantity": False,
                    }
                )
                continue

            # Sort alternatives: cheapest first, then fastest delivery, then
            # highest reliability
            alternative_suppliers.sort(
                key=lambda s: (
                    s["unit_price"],
                    s["delivery_days"],
                    -s["reliability"],
                )
            )

            # Greedy allocation: take from cheapest suppliers first until
            # shortage_qty is covered
            remaining = shortage_qty
            selected: List[Dict[str, Any]] = []
            total_cost = 0.0
            max_delivery = 0

            for alt in alternative_suppliers:
                if remaining <= 0:
                    break
                take = min(remaining, alt["qty_offered"])
                selected.append(
                    {
                        "supplier_id": alt["supplier_id"],
                        "supplier_name": alt["supplier_name"],
                        "qty_to_order": take,
                        "unit_price": alt["unit_price"],
                        "line_cost": round(take * alt["unit_price"], 2),
                        "delivery_days": alt["delivery_days"],
                        "unit": alt["unit"],
                    }
                )
                total_cost += take * alt["unit_price"]
                max_delivery = max(max_delivery, alt["delivery_days"])
                remaining -= take

            covers_full = remaining <= 0

            split_options.append(
                {
                    "shortage_supplier_id": shortage["supplier_id"],
                    "shortage_supplier_name": shortage["supplier_name"],
                    "sku": sku,
                    "shortage_qty": shortage_qty,
                    "coverable": covers_full,
                    "reason": (
                        "Covered by alternative suppliers"
                        if covers_full
                        else "Partially covered — remaining qty unfulfilled"
                    ),
                    "suppliers": selected,
                    "total_cost": round(total_cost, 2),
                    "max_delivery_days": max_delivery,
                    "covers_full_quantity": covers_full,
                }
            )

        # Sort split options by total cost (ascending), putting coverable ones
        # first
        split_options.sort(
            key=lambda o: (
                not o["covers_full_quantity"],
                o["total_cost"] if o["total_cost"] is not None else float("inf"),
            )
        )

        return split_options

    def should_recommend_split(
        self,
        split_options: List[Dict[str, Any]],
        primary_response: Dict[str, Any],
        required_qty: float,
    ) -> bool:
        """Decide whether to recommend a split purchase.

        A split is recommended ONLY when:
        - It is necessary (primary supplier cannot fulfil full qty AND no
          single alternative can cover the full qty), OR
        - It is beneficial (total cost of split is lower than buying full
          qty from the most expensive viable single supplier).

        Does NOT recommend splitting just for variety.
        """
        coverable_options = [o for o in split_options if o["covers_full_quantity"]]
        if not coverable_options:
            return False

        # If primary supplier can fulfil full qty, only split if cheaper
        if primary_response.get("can_fulfil") == "FULL":
            primary_total = float(primary_response.get("total_price", 0))
            cheapest_split = min(
                o["total_cost"] for o in coverable_options if o["total_cost"]
            )
            # Only split if it saves at least 1% (avoid noise from rounding)
            return cheapest_split < primary_total * 0.99

        # Primary cannot fulfil full — split is necessary if any option covers
        return True

    def _get_supplier_reliability(self, supplier_id: str) -> float:
        """Get supplier reliability score from the database."""
        info = self.catalogue_db.get_supplier_info(supplier_id)
        if info:
            return float(info.get("reliability_score", 0.5))
        return 0.5
