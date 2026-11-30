-- =============================================================================
-- AI Procurement Agent — SQLite Database Schema
-- =============================================================================
-- Tables:
--   suppliers        - Supplier master data
--   categories       - Raw-material categories
--   catalogue        - Supplier product catalogue (seed data ~36 entries)
--   rfq              - Request for Quotation from manager
--   quote            - Supplier quotation response (NOT a purchase)
--   quotation_history - Historical quotes received (market trend data)
--   price_history    - CONFIRMED purchases only (written after PO approval)
--   purchase_order   - Purchase Orders (one per supplier, linked by rfq_id)
--   po_line          - PO line items
--
-- V1: Simulated suppliers only. No real integrations.
-- =============================================================================

PRAGMA foreign_keys = ON;

-- --------------------------------------------------------
-- Suppliers
-- --------------------------------------------------------
CREATE TABLE IF NOT EXISTS suppliers (
    supplier_id    TEXT PRIMARY KEY,      -- S1, S2, ... S6
    name           TEXT NOT NULL,
    location       TEXT,
    reliability_score  REAL DEFAULT 1.0,  -- 0.0 to 1.0
    on_time_rate   REAL DEFAULT 1.0,      -- 0.0 to 1.0
    created_at     TEXT NOT NULL DEFAULT (datetime('now'))
);

-- --------------------------------------------------------
-- Categories
-- --------------------------------------------------------
CREATE TABLE IF NOT EXISTS categories (
    category_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT NOT NULL UNIQUE,  -- e.g. "Wood and timber"
    keywords      TEXT NOT NULL,         -- comma-separated keywords for routing
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);

-- --------------------------------------------------------
-- Catalogue (supplier product list)
-- --------------------------------------------------------
CREATE TABLE IF NOT EXISTS catalogue (
    sku             TEXT NOT NULL,
    supplier_id     TEXT NOT NULL,
    category_id     INTEGER NOT NULL,
    product_name    TEXT NOT NULL,
    spec_json       TEXT NOT NULL,       -- JSON: grade, thickness, size, etc.
    unit            TEXT NOT NULL,       -- kg, sheet, pcs, meter, etc.
    price           REAL NOT NULL,       -- INR per unit
    stock_qty       REAL NOT NULL,       -- available quantity
    moq             REAL NOT NULL DEFAULT 1,  -- minimum order quantity
    delivery_days   INTEGER NOT NULL,    -- lead time in days
    quality_grade   TEXT NOT NULL,       -- Commercial, Premium, etc.
    weight_per_unit REAL,                -- kg per unit (for conversions)
    is_unique       INTEGER DEFAULT 0,   -- 1 if supplier-specific product
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (sku, supplier_id),
    FOREIGN KEY (supplier_id) REFERENCES suppliers(supplier_id) ON DELETE CASCADE,
    FOREIGN KEY (category_id) REFERENCES categories(category_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_catalogue_category ON catalogue(category_id);
CREATE INDEX IF NOT EXISTS idx_catalogue_sku ON catalogue(sku);

-- --------------------------------------------------------
-- RFQ (Request for Quotation)
-- --------------------------------------------------------
CREATE TABLE IF NOT EXISTS rfq (
    rfq_id         TEXT PRIMARY KEY,
    created_at     TEXT NOT NULL DEFAULT (datetime('now')),
    raw_message    TEXT NOT NULL,         -- manager's natural-language request
    product        TEXT NOT NULL,
    qty            REAL NOT NULL,
    unit           TEXT NOT NULL,
    grade          TEXT,
    deadline       TEXT,                  -- required delivery date
    location       TEXT,
    status         TEXT NOT NULL DEFAULT 'open',  -- open, quoted, approved, rejected
    total_cost     REAL DEFAULT 0,
    recommended_supplier_id TEXT,
    reason         TEXT
);

-- --------------------------------------------------------
-- Quote (supplier response to RFQ)
-- NOT an actual purchase. Stored for quotation_history only.
-- --------------------------------------------------------
CREATE TABLE IF NOT EXISTS quote (
    quote_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    rfq_id         TEXT NOT NULL,
    supplier_id    TEXT NOT NULL,
    sku            TEXT NOT NULL,
    unit_price     REAL NOT NULL,
    total_price    REAL NOT NULL,
    qty_available  REAL NOT NULL,
    qty_offered    REAL NOT NULL,
    delivery_days  INTEGER NOT NULL,
    can_fulfil     TEXT NOT NULL,       -- FULL, PARTIAL, NO
    notes          TEXT,
    created_at     TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (rfq_id) REFERENCES rfq(rfq_id) ON DELETE CASCADE,
    FOREIGN KEY (supplier_id) REFERENCES suppliers(supplier_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_quote_rfq ON quote(rfq_id);

-- --------------------------------------------------------
-- Quotation History (market trend data)
-- Snapshots of quotes received. NOT actual purchases.
-- --------------------------------------------------------
CREATE TABLE IF NOT EXISTS quotation_history (
    hist_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    rfq_id        TEXT NOT NULL,
    supplier_id   TEXT NOT NULL,
    sku           TEXT NOT NULL,
    unit_price    REAL NOT NULL,
    quoted_at     TEXT NOT NULL DEFAULT (datetime('now')),
    quote_status  TEXT NOT NULL DEFAULT 'ACTIVE',  -- ACTIVE, SELECTED, REJECTED
    FOREIGN KEY (rfq_id) REFERENCES rfq(rfq_id) ON DELETE CASCADE,
    FOREIGN KEY (supplier_id) REFERENCES suppliers(supplier_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_quotation_history_sku ON quotation_history(sku);
CREATE INDEX IF NOT EXISTS idx_quotation_history_supplier ON quotation_history(supplier_id);

-- --------------------------------------------------------
-- Price History (CONFIRMED purchases only)
-- Written ONLY after manager approval + PO confirmation.
-- This is the source of truth for Feature A (price memory).
-- --------------------------------------------------------
CREATE TABLE IF NOT EXISTS price_history (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    po_line_id    INTEGER NOT NULL,
    supplier_id   TEXT NOT NULL,
    sku           TEXT NOT NULL,
    purchase_date TEXT NOT NULL DEFAULT (datetime('now')),
    qty           REAL NOT NULL,
    unit_price    REAL NOT NULL,       -- confirmed purchase price in INR
    FOREIGN KEY (po_line_id) REFERENCES po_line(po_line_id) ON DELETE CASCADE,
    FOREIGN KEY (supplier_id) REFERENCES suppliers(supplier_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_price_history_sku ON price_history(sku);
CREATE INDEX IF NOT EXISTS idx_price_history_supplier ON price_history(supplier_id);

-- --------------------------------------------------------
-- Purchase Order (one per supplier, linked by rfq_id)
-- Split orders = separate PO rows, same rfq_id.
-- --------------------------------------------------------
CREATE TABLE IF NOT EXISTS purchase_order (
    po_id          TEXT PRIMARY KEY,
    rfq_id         TEXT NOT NULL,
    supplier_id    TEXT NOT NULL,
    po_number      TEXT NOT NULL UNIQUE,
    created_at     TEXT NOT NULL DEFAULT (datetime('now')),
    status         TEXT NOT NULL DEFAULT 'DRAFT',  -- DRAFT, APPROVED, SENT, COMPLETED
    total_amount   REAL NOT NULL DEFAULT 0,
    FOREIGN KEY (rfq_id) REFERENCES rfq(rfq_id) ON DELETE CASCADE,
    FOREIGN KEY (supplier_id) REFERENCES suppliers(supplier_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_po_rfq ON purchase_order(rfq_id);
CREATE INDEX IF NOT EXISTS idx_po_supplier ON purchase_order(supplier_id);

-- --------------------------------------------------------
-- PO Line Items
-- --------------------------------------------------------
CREATE TABLE IF NOT EXISTS po_line (
    po_line_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    po_id         TEXT NOT NULL,
    sku           TEXT NOT NULL,
    qty           REAL NOT NULL,
    unit_price    REAL NOT NULL,
    total         REAL NOT NULL,
    FOREIGN KEY (po_id) REFERENCES purchase_order(po_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_po_line_po ON po_line(po_id);
