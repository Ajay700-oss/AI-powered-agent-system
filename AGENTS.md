# AI Procurement Agent — Project Instructions

## 1. Project Overview

We are building an AI Procurement Agent for Small Manufacturers.

The application helps small businesses request raw materials from multiple suppliers, collect quotations, compare prices and availability, handle shortages, recommend purchasing options, and generate Purchase Orders after manager approval.

The goal is to reduce manual procurement work and help managers make better purchasing decisions.

## 2. Locked Architecture

The following architecture is finalized and must not be changed without explicit approval from the project owner.

- Exactly 1 Main Procurement Agent.
- Exactly 6 Supplier Sub-Agents.
- Exactly 5 raw-material categories.
- Each category must have exactly 3 supplier agents.
- Approximately 36 catalogue entries across the 6 suppliers.
- Supplier catalogues contain shared SKUs for comparison and some unique products for realism.

Do not add more agents, remove agents, or change supplier assignments without approval.

## 3. Raw-Material Categories

The five categories are:

1. Wood and timber
2. Metal materials
3. Hardware and fittings
4. Finishing materials
5. Packaging materials

## 4. Supplier Agent Assignments

The six supplier agents have the following fixed category assignments:

| Supplier Agent | Categories |
|---|---|
| S1 | Wood and timber, Hardware and fittings |
| S2 | Metal materials, Hardware and fittings, Packaging materials |
| S3 | Wood and timber, Finishing materials |
| S4 | Metal materials, Packaging materials |
| S5 | Wood and timber, Hardware and fittings, Finishing materials |
| S6 | Metal materials, Finishing materials, Packaging materials |

Every category must be covered by exactly three supplier agents.

## 5. Supplier Agent Responsibilities

Each Supplier Agent must:

1. Receive a structured RFQ from the Main Agent.
2. Check only its own predefined catalogue.
3. Check product specifications and available stock.
4. Determine whether it can provide the full quantity, partial quantity, or cannot supply.
5. Return a structured quotation or decline response.

Supplier Agents must not:

- Compare other suppliers.
- Recommend which supplier the manager should select.
- Communicate with other Supplier Agents.
- Negotiate independently.
- Contact the manager directly.
- Perform web searches.
- Make purchases.

The Main Agent is responsible for all orchestration, comparison, recommendations, and purchasing workflow.

## 6. RFQ, Catalogue, and Quote

RFQ means Request for Quotation.

An RFQ contains the manager's material requirements, such as:

- Product or material.
- Quantity.
- Unit.
- Required specifications.
- Required delivery date.

A catalogue is the predefined product list belonging to a supplier. It contains product specifications, SKU, unit, price, stock, and relevant supplier details.

A quote is the supplier's response to an RFQ. It contains the offered product, quantity, price, availability, delivery information, and quotation status.

The workflow is:

RFQ → Supplier's own catalogue → Quote

Product comparison must use the same SKU or equivalent validated specifications and compatible units.

Do not compare different products or incompatible units as if they were identical.

## 7. Price Memory and Database Rules

Use one SQL database for the application.

SQLite is the planned database for the initial version.

Keep quotation history and actual purchase history separate.

### quotation_history

Stores supplier quotations received for RFQs.

It may contain accepted and rejected quotations.

A quotation is not an actual purchase.

### price_history

Stores confirmed purchase prices and actual purchase records.

The Main Agent must retrieve relevant previous purchase prices from price_history before making its final purchasing recommendation.

The Main Agent should compare current supplier quotations against previous confirmed purchase prices.

Never write a supplier quotation directly into price_history.

Never update actual purchase history merely because a supplier submitted a quote.

## 8. Price History Update Trigger

The price_history table must be updated immediately after the manager approves and confirms the Purchase Order.

Do not wait for delivery completion.

The workflow is:

1. Manager approves the purchase.
2. Purchase Order is confirmed.
3. Write the confirmed purchase price into price_history.
4. Delivery may happen later.
5. Update the Purchase Order status to COMPLETED when the materials are received.

Price history represents the confirmed purchase price in our simulated procurement workflow.

Do not confuse PO confirmation with delivery completion.

## 9. Partial Availability and Shortage Handling

When a supplier cannot provide the complete requested quantity:

1. The Main Agent identifies the shortage.
2. It requests relevant quotations from other suppliers.
3. It calculates possible split-purchase options.
4. It compares total cost, quantity, delivery time, and supplier reliability.
5. It presents suitable options to the manager.

Split orders should be recommended only when beneficial or necessary.

Do not split an order unnecessarily.

The Main Agent must calculate quantities and costs using deterministic code, not rely on an LLM for arithmetic.

## 10. Purchase Order and Approval Workflow

The manager must always make the final purchasing decision.

No automatic purchasing or payment is allowed.

The manager must be able to approve or reject the recommendation.

After approval:

- A single-supplier purchase generates one Purchase Order.
- A split purchase generates a separate Purchase Order for each supplier.
- All Purchase Orders belonging to the same request must share the same rfq_id.

Purchase Order statuses must follow the planned workflow:

DRAFT → APPROVED → SENT

Delivery completion must be tracked separately using a COMPLETED status.

Do not generate or confirm purchases without manager approval.

Do not automatically send Purchase Orders to real suppliers.

## 11. Main Procurement Workflow

The complete workflow is:

1. Manager submits a natural-language procurement request.
2. Main Agent extracts the material requirements.
3. Main Agent identifies the correct category.
4. Main Agent routes the RFQ to the relevant three Supplier Agents.
5. Supplier Agents check their own catalogues.
6. Supplier Agents return structured quotes or declines.
7. Main Agent retrieves relevant purchase history.
8. Main Agent validates and compares quotations.
9. Main Agent handles shortages and calculates split options when necessary.
10. Main Agent presents a recommendation with reasons.
11. Manager approves or rejects the recommendation.
12. System generates the required Purchase Order or Orders.
13. After PO confirmation, update price_history.
14. Delivery completion updates the PO status separately.

## 12. V1 Scope Restrictions

The initial version uses simulated suppliers only.

Do not implement the following in V1 unless explicitly approved:

- Real supplier integrations.
- WhatsApp messaging.
- Email communication with suppliers.
- Web search for suppliers or prices.
- Automatic purchasing.
- Automatic payments.
- Negotiation loops.
- Supplier-to-supplier communication.
- More than six Supplier Agents.

The application should be designed so real supplier integrations can be added in the future, but they are not part of V1.

## 13. AI and Deterministic Logic

Use the LLM where language understanding and explanation are useful.

Suitable LLM tasks include:

- Understanding the manager's natural-language request.
- Extracting material requirements into structured data.
- Explaining supplier comparisons.
- Explaining recommendations in simple language.

Use deterministic Python code for:

- Category routing where rules are defined.
- SKU and specification validation.
- Stock and quantity calculations.
- Unit conversion when reliable conversion data exists.
- Price comparisons.
- Total cost calculations.
- Supplier scoring.
- Split-order calculations.
- Purchase Order totals.
- Database updates and validation.

Do not allow the LLM to invent prices, stock quantities, supplier details, or purchase history.

All purchasing decisions must be based on validated application data.

## 14. Development Rules

Before implementation:

- Review the existing project files.
- Explain the proposed implementation approach.
- Follow the finalized architecture.
- Do not silently change the project scope.
- Do not add unnecessary technologies or dependencies.
- Do not start coding when the project owner asks only for planning or review.

During implementation:

- Work phase by phase.
- Explain important changes in simple English.
- Prefer small, testable changes.
- Keep business logic separate from UI code.
- Add tests for important procurement rules.
- Do not overwrite existing work without checking it first.

If a requirement is unclear or conflicts with this file, stop and ask the project owner before making a major decision.

## 15. Project Owner's Approval

The architecture and business rules in this file are finalized.

Any proposed change to the number of agents, supplier assignments, categories, price-history trigger, split-order workflow, or manager approval process requires explicit approval from the project owner.
