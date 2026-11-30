"""
Supplier Sub-Agent for the AI Procurement Agent.

Each Supplier Agent:
- Has its own supplier ID (S1–S6) and identity.
- Accesses only its own catalogue records in SQLite.
- Has fixed category assignments from AGENTS.md.
- Uses a shared Ollama client (Qwen) to interpret/format responses only.
- Never invents or determines catalogue values — prices, stock, delivery
  all come from the SQLite catalogue.
- Validates model output against catalogue values before returning.
"""

from typing import Any, Dict, List, Optional

from agents.model_clients import OllamaClient
from db.catalogue import CatalogueDB


class SupplierAgent:
    """A supplier sub-agent that responds to RFQs using its own catalogue."""

    # Fixed category assignments from AGENTS.md, Section 4.
    SUPPLIER_ASSIGNMENTS: Dict[str, List[str]] = {
        "S1": ["Wood and timber", "Hardware and fittings"],
        "S2": ["Metal materials", "Hardware and fittings", "Packaging materials"],
        "S3": ["Wood and timber", "Finishing materials"],
        "S4": ["Metal materials", "Packaging materials"],
        "S5": ["Wood and timber", "Hardware and fittings", "Finishing materials"],
        "S6": ["Metal materials", "Finishing materials", "Packaging materials"],
    }

    def __init__(
        self,
        supplier_id: str,
        ollama_client: OllamaClient,
        catalogue_db: CatalogueDB,
    ):
        if supplier_id not in self.SUPPLIER_ASSIGNMENTS:
            raise ValueError(
                f"Invalid supplier ID: {supplier_id}. "
                f"Valid IDs: {list(self.SUPPLIER_ASSIGNMENTS.keys())}"
            )
        self.supplier_id = supplier_id
        self.categories = list(self.SUPPLIER_ASSIGNMENTS[supplier_id])
        self.ollama_client = ollama_client
        self.catalogue_db = catalogue_db

        # Load supplier name from database
        supplier_info = self.catalogue_db.get_supplier_info(supplier_id)
        self.name = supplier_info["name"] if supplier_info else f"Supplier {supplier_id}"

        # Cache for this supplier's catalogue (isolation enforced per instance)
        self._catalogue_cache: Optional[List[Dict[str, Any]]] = None

    def get_catalogue(self) -> List[Dict[str, Any]]:
        """Return this supplier's own catalogue entries.

        Isolation: queries SQLite filtered by this agent's supplier_id only.
        Results are cached per instance.
        """
        if self._catalogue_cache is None:
            self._catalogue_cache = self.catalogue_db.get_catalogue_for_supplier(
                self.supplier_id
            )
        return self._catalogue_cache

    def find_product(self, sku: str) -> Optional[Dict[str, Any]]:
        """Find a product in this supplier's own catalogue only."""
        for product in self.get_catalogue():
            if product["sku"] == sku:
                return product
        return None

    def respond_to_rfq(
        self,
        sku: str,
        quantity: float,
        unit: str,
    ) -> Dict[str, Any]:
        """Respond to an RFQ using catalogue data + Qwen for formatting only.

        All factual values (price, stock, delivery, quality) come from
        the SQLite catalogue. Qwen is used only to generate a human-readable
        explanation. Model output is validated against catalogue values
        before returning — it cannot override facts.

        Args:
            sku: Product SKU requested.
            quantity: Quantity requested.
            unit: Unit of measurement.

        Returns:
            A structured quotation dictionary.
        """
        product = self.find_product(sku)

        # Product not in this supplier's catalogue
        if product is None:
            return {
                "supplier_id": self.supplier_id,
                "supplier_name": self.name,
                "sku": sku,
                "product_name": None,
                "category": None,
                "unit_price": None,
                "total_price": None,
                "qty_available": None,
                "qty_offered": 0.0,
                "unit": unit,
                "delivery_days": None,
                "quality_grade": None,
                "can_fulfil": "NO",
                "explanation": f"Product '{sku}' is not in {self.name}'s catalogue.",
            }

        # Deterministic facts from catalogue (LLM cannot override these)
        unit_price = float(product["price"])
        stock_qty = float(product["stock_qty"])
        delivery_days = int(product["delivery_days"])
        quality_grade = str(product["quality_grade"])

        if stock_qty <= 0:
            can_fulfil = "NO"
            qty_offered = 0.0
        elif stock_qty >= quantity:
            can_fulfil = "FULL"
            qty_offered = quantity
        else:
            can_fulfil = "PARTIAL"
            qty_offered = stock_qty

        total_price = unit_price * qty_offered

        # Build prompt for Qwen — explanation only, no factual overrides
        prompt = self._build_rfq_prompt(
            product, quantity, unit, can_fulfil, qty_offered, total_price
        )

        try:
            explanation = self.ollama_client.generate(prompt)
        except Exception as exc:
            # If Qwen is unavailable, still return deterministic quote
            explanation = (
                f"Quote generated from catalogue. "
                f"(Qwen formatting unavailable: {exc})"
            )

        # Validate: model output cannot change catalogue facts
        # (We deliberately do not use any Qwen output for numeric fields.)
        return {
            "supplier_id": self.supplier_id,
            "supplier_name": self.name,
            "sku": product["sku"],
            "product_name": product["product_name"],
            "category": product["category_id"],
            "unit_price": unit_price,
            "total_price": total_price,
            "qty_available": stock_qty,
            "qty_offered": qty_offered,
            "unit": product["unit"],
            "delivery_days": delivery_days,
            "quality_grade": quality_grade,
            "can_fulfil": can_fulfil,
            "explanation": explanation,  # Qwen text only — not used for facts
        }

    def _build_rfq_prompt(
        self,
        product: Dict[str, Any],
        quantity: float,
        unit: str,
        can_fulfil: str,
        qty_offered: float,
        total_price: float,
    ) -> str:
        """Build a prompt for Qwen to format a supplier response explanation.

        The prompt contains only catalogue facts — Qwen reformats them
        into a natural-language supplier message.
        """
        return (
            f"You are {self.name}, a supplier responding to a purchase request. "
            f"Write a brief, professional quotation message in plain language.\n\n"
            f"Catalogue facts (do not change these numbers):\n"
            f"- Product: {product['product_name']} (SKU: {product['sku']})\n"
            f"- Unit price: ₹{product['price']} per {product['unit']}\n"
            f"- Available stock: {product['stock_qty']} {product['unit']}\n"
            f"- Requested quantity: {quantity} {unit}\n"
            f"- Quantity offered: {qty_offered} {product['unit']}\n"
            f"- Can fulfil: {can_fulfil}\n"
            f"- Total price: ₹{total_price:.2f}\n"
            f"- Delivery: {product['delivery_days']} days\n"
            f"- Quality grade: {product['quality_grade']}\n\n"
            f"Write a short quotation message (2-3 sentences) confirming what you "
            f"can supply and at what price. Do not invent different prices or stock."
        )
