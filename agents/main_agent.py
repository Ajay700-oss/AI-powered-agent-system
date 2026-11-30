"""
Main Procurement Agent for the AI Procurement Agent.

Uses Google Gemini API for natural language understanding.
Orchestrates supplier agents, comparisons, and purchasing workflow
(in later phases).

Phase 2 scope: model client integration and agent class structure only.
"""

import json
import logging
from typing import Any, Dict, Optional

from agents.model_clients import GeminiClient

logger = logging.getLogger(__name__)


class MainProcurementAgent:
    """Main procurement agent using the Gemini API.

    Responsibilities (Phase 2):
    - Parse natural-language procurement requests into structured data.
    - Hold a reference to the Gemini client.

    Later phases will add:
    - Routing RFQs to relevant supplier agents.
    - Comparing quotations.
    - Price memory lookup.
    - Shortage handling and split-order logic.
    - Purchase order generation after manager approval.
    """

    def __init__(self, gemini_client: GeminiClient):
        self.gemini_client = gemini_client
        self.agent_id = "MAIN"

    def parse_requirement(self, raw_message: str) -> Dict[str, Any]:
        """Parse a natural-language procurement request into structured data.

        Uses Gemini to extract: product, quantity, unit, grade, deadline, location.
        Falls back to a minimal structure if parsing fails.

        Args:
            raw_message: The manager's natural-language request.

        Returns:
            A dictionary with extracted requirements.
        """
        prompt = (
            "You are a procurement assistant. Extract structured requirements "
            "from the following manager request. Return ONLY valid JSON.\n\n"
            f'Request: "{raw_message}"\n\n'
            "Return JSON with these keys (use null for missing values):\n"
            "- product: product or material name\n"
            "- quantity: numeric quantity\n"
            "- unit: unit of measurement (kg, sheet, pcs, etc.)\n"
            "- grade: quality grade if mentioned\n"
            "- deadline: required delivery date\n"
            "- location: delivery location\n"
        )

        try:
            response = self.gemini_client.generate_text(prompt)
            # Extract JSON from the response (handle markdown code blocks)
            start = response.find("{")
            end = response.rfind("}") + 1
            if start >= 0 and end > start:
                json_str = response[start:end]
                parsed = json.loads(json_str)
                parsed["raw_message"] = raw_message
                return parsed
        except (json.JSONDecodeError, ValueError, RuntimeError) as exc:
            logger.warning(f"Failed to parse Gemini response: {exc}")

        # Fallback: return minimal structure
        return {
            "product": None,
            "quantity": None,
            "unit": None,
            "grade": None,
            "deadline": None,
            "location": None,
            "raw_message": raw_message,
            "parse_error": "Could not parse with Gemini",
        }
