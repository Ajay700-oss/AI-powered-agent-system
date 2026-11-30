"""
Supplier catalogue seed data for the AI Procurement Agent.

Creates ~36 catalogue entries across 6 suppliers following the locked architecture:

Category coverage (each category has exactly 3 suppliers):
  Wood and timber        -> S1, S3, S5
  Metal materials        -> S2, S4, S6
  Hardware and fittings  -> S1, S2, S5
  Finishing materials    -> S3, S5, S6
  Packaging materials    -> S2, S4, S6

Shared SKUs exist for like-for-like comparison within each category.
Some products are supplier-specific for realism.
"""

import json
import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "procurement.db"
SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"

# --------------------------------------------------------
# Suppliers (S1–S6)
# --------------------------------------------------------
SUPPLIERS = [
    {"supplier_id": "S1", "name": "ABC Timber Works", "location": "Coimbatore",
     "reliability_score": 0.92, "on_time_rate": 0.88},
    {"supplier_id": "S2", "name": "Steel & Metal Traders", "location": "Chennai",
     "reliability_score": 0.89, "on_time_rate": 0.85},
    {"supplier_id": "S3", "name": "Plywood & Finishing Co", "location": "Bangalore",
     "reliability_score": 0.94, "on_time_rate": 0.91},
    {"supplier_id": "S4", "name": "Industrial Packaging & Metal", "location": "Pune",
     "reliability_score": 0.87, "on_time_rate": 0.82},
    {"supplier_id": "S5", "name": "Universal Hardware & Wood", "location": "Hyderabad",
     "reliability_score": 0.90, "on_time_rate": 0.86},
    {"supplier_id": "S6", "name": "Premium Metal & Finishing", "location": "Delhi",
     "reliability_score": 0.88, "on_time_rate": 0.84},
]

# --------------------------------------------------------
# Categories
# --------------------------------------------------------
CATEGORIES = [
    {"category_id": 1, "name": "Wood and timber",
     "keywords": "plywood,timber,wood,sheet,board"},
    {"category_id": 2, "name": "Metal materials",
     "keywords": "steel,metal,tmt,angle,plate,aluminum"},
    {"category_id": 3, "name": "Hardware and fittings",
     "keywords": "hinge,screw,lock,handle,bolt,fitting"},
    {"category_id": 4, "name": "Finishing materials",
     "keywords": "varnish,paint,polish,lacquer,finish"},
    {"category_id": 5, "name": "Packaging materials",
     "keywords": "carton,box,packaging,strapping,bubble,wrap,tape,bag"},
]

# --------------------------------------------------------
# Catalogue entries (~36 total, 6 per supplier)
# Shared SKUs enable like-for-like comparison within categories.
# --------------------------------------------------------
CATALOGUE = [
    # ===== S1: Wood and timber + Hardware and fittings =====
    {"sku": "PLY-COM-18MM", "supplier_id": "S1", "category_id": 1,
     "product_name": "Commercial Grade Plywood 18mm",
     "spec_json": json.dumps({"grade": "Commercial", "thickness_mm": 18, "size": "8x4 ft"}),
     "unit": "sheet", "price": 1650.0, "stock_qty": 400.0, "moq": 10.0,
     "delivery_days": 5, "quality_grade": "Commercial", "weight_per_unit": 22.0, "is_unique": 0},
    {"sku": "TIM-SAL-4FT", "supplier_id": "S1", "category_id": 1,
     "product_name": "Sal Timber 4ft",
     "spec_json": json.dumps({"grade": "Commercial", "length_ft": 4, "type": "Sal"}),
     "unit": "pcs", "price": 890.0, "stock_qty": 150.0, "moq": 5.0,
     "delivery_days": 4, "quality_grade": "Commercial", "weight_per_unit": 8.0, "is_unique": 1},
    {"sku": "HRD-HNG-4IN", "supplier_id": "S1", "category_id": 3,
     "product_name": "Brass Hinges 4 inch",
     "spec_json": json.dumps({"material": "Brass", "size_in": 4, "type": "Butt Hinge"}),
     "unit": "pcs", "price": 45.0, "stock_qty": 500.0, "moq": 20.0,
     "delivery_days": 3, "quality_grade": "Commercial", "weight_per_unit": 0.05, "is_unique": 0},
    {"sku": "HRD-SCR-50MM", "supplier_id": "S1", "category_id": 3,
     "product_name": "Wood Screws 50mm",
     "spec_json": json.dumps({"material": "Steel", "length_mm": 50, "type": "Wood Screw"}),
     "unit": "box", "price": 120.0, "stock_qty": 200.0, "moq": 5.0,
     "delivery_days": 3, "quality_grade": "Commercial", "weight_per_unit": 0.5, "is_unique": 0},
    {"sku": "PLY-WP-12MM", "supplier_id": "S1", "category_id": 1,
     "product_name": "Waterproof Plywood 12mm",
     "spec_json": json.dumps({"grade": "Waterproof (BWR)", "thickness_mm": 12, "size": "8x4 ft"}),
     "unit": "sheet", "price": 1420.0, "stock_qty": 90.0, "moq": 5.0,
     "delivery_days": 6, "quality_grade": "Premium", "weight_per_unit": 18.0, "is_unique": 1},
    {"sku": "HRD-LOCK-MORT", "supplier_id": "S1", "category_id": 3,
     "product_name": "Mortise Lock",
     "spec_json": json.dumps({"material": "Brass", "type": "Mortise", "finish": "Antique"}),
     "unit": "pcs", "price": 350.0, "stock_qty": 80.0, "moq": 2.0,
     "delivery_days": 5, "quality_grade": "Premium", "weight_per_unit": 0.4, "is_unique": 1},

    # ===== S2: Metal materials + Hardware and fittings + Packaging materials =====
    {"sku": "STL-TMT-12MM", "supplier_id": "S2", "category_id": 2,
     "product_name": "TMT Steel Bar 12mm",
     "spec_json": json.dumps({"grade": "Fe500", "diameter_mm": 12, "type": "TMT Bar"}),
     "unit": "kg", "price": 68.0, "stock_qty": 2000.0, "moq": 50.0,
     "delivery_days": 4, "quality_grade": "Commercial", "weight_per_unit": 1.0, "is_unique": 0},
    {"sku": "STL-ANG-40MM", "supplier_id": "S2", "category_id": 2,
     "product_name": "Angle Iron 40mm",
     "spec_json": json.dumps({"grade": "Mild Steel", "size_mm": "40x40x5", "type": "Angle"}),
     "unit": "kg", "price": 72.0, "stock_qty": 1200.0, "moq": 50.0,
     "delivery_days": 4, "quality_grade": "Commercial", "weight_per_unit": 1.0, "is_unique": 0},
    {"sku": "HRD-HNG-4IN", "supplier_id": "S2", "category_id": 3,
     "product_name": "Brass Hinges 4 inch",
     "spec_json": json.dumps({"material": "Brass", "size_in": 4, "type": "Butt Hinge"}),
     "unit": "pcs", "price": 48.0, "stock_qty": 450.0, "moq": 20.0,
     "delivery_days": 3, "quality_grade": "Commercial", "weight_per_unit": 0.05, "is_unique": 0},
    {"sku": "PKG-CTN-5PLY", "supplier_id": "S2", "category_id": 5,
     "product_name": "Corrugated Carton 5-ply",
     "spec_json": json.dumps({"ply": 5, "size_cm": "30x20x15", "type": "Carton Box"}),
     "unit": "pcs", "price": 18.0, "stock_qty": 1000.0, "moq": 100.0,
     "delivery_days": 2, "quality_grade": "Commercial", "weight_per_unit": 0.3, "is_unique": 0},
    {"sku": "PKG-STRAP-PP", "supplier_id": "S2", "category_id": 5,
     "product_name": "PP Strapping Roll",
     "spec_json": json.dumps({"material": "Polypropylene", "width_mm": 12, "length_m": 1000}),
     "unit": "roll", "price": 150.0, "stock_qty": 150.0, "moq": 5.0,
     "delivery_days": 3, "quality_grade": "Commercial", "weight_per_unit": 5.0, "is_unique": 1},
    {"sku": "PKG-BUB-1M", "supplier_id": "S2", "category_id": 5,
     "product_name": "Bubble Wrap 1m width",
     "spec_json": json.dumps({"width_m": 1, "length_m": 50, "bubble_size_mm": 10}),
     "unit": "roll", "price": 320.0, "stock_qty": 60.0, "moq": 2.0,
     "delivery_days": 4, "quality_grade": "Premium", "weight_per_unit": 2.0, "is_unique": 1},

    # ===== S3: Wood and timber + Finishing materials =====
    {"sku": "PLY-COM-18MM", "supplier_id": "S3", "category_id": 1,
     "product_name": "Commercial Grade Plywood 18mm",
     "spec_json": json.dumps({"grade": "Commercial", "thickness_mm": 18, "size": "8x4 ft"}),
     "unit": "sheet", "price": 1580.0, "stock_qty": 60.0, "moq": 10.0,
     "delivery_days": 3, "quality_grade": "Commercial", "weight_per_unit": 22.0, "is_unique": 0},
    {"sku": "PLY-MR-19MM", "supplier_id": "S3", "category_id": 1,
     "product_name": "Moisture Resistant Plywood 19mm",
     "spec_json": json.dumps({"grade": "MR", "thickness_mm": 19, "size": "8x4 ft"}),
     "unit": "sheet", "price": 1750.0, "stock_qty": 180.0, "moq": 10.0,
     "delivery_days": 5, "quality_grade": "Commercial", "weight_per_unit": 24.0, "is_unique": 1},
    {"sku": "FIN-VAR-1L", "supplier_id": "S3", "category_id": 4,
     "product_name": "Clear Varnish 1L",
     "spec_json": json.dumps({"type": "Clear Varnish", "volume_l": 1, "finish": "Gloss"}),
     "unit": "liter", "price": 280.0, "stock_qty": 120.0, "moq": 5.0,
     "delivery_days": 3, "quality_grade": "Commercial", "weight_per_unit": 1.0, "is_unique": 0},
    {"sku": "FIN-PNT-EMU", "supplier_id": "S3", "category_id": 4,
     "product_name": "Emulsion Paint 5L",
     "spec_json": json.dumps({"type": "Emulsion", "volume_l": 5, "finish": "Matte"}),
     "unit": "liter", "price": 220.0, "stock_qty": 80.0, "moq": 5.0,
     "delivery_days": 4, "quality_grade": "Commercial", "weight_per_unit": 5.5, "is_unique": 0},
    {"sku": "TIM-TEK-4FT", "supplier_id": "S3", "category_id": 1,
     "product_name": "Teak Timber 4ft",
     "spec_json": json.dumps({"grade": "Premium", "length_ft": 4, "type": "Teak"}),
     "unit": "pcs", "price": 1200.0, "stock_qty": 50.0, "moq": 2.0,
     "delivery_days": 7, "quality_grade": "Premium", "weight_per_unit": 10.0, "is_unique": 1},
    {"sku": "FIN-POL-1L", "supplier_id": "S3", "category_id": 4,
     "product_name": "Furniture Polish 1L",
     "spec_json": json.dumps({"type": "Polish", "volume_l": 1, "surface": "Wood"}),
     "unit": "liter", "price": 310.0, "stock_qty": 70.0, "moq": 5.0,
     "delivery_days": 3, "quality_grade": "Premium", "weight_per_unit": 1.0, "is_unique": 1},

    # ===== S4: Metal materials + Packaging materials =====
    {"sku": "STL-TMT-12MM", "supplier_id": "S4", "category_id": 2,
     "product_name": "TMT Steel Bar 12mm",
     "spec_json": json.dumps({"grade": "Fe500", "diameter_mm": 12, "type": "TMT Bar"}),
     "unit": "kg", "price": 64.0, "stock_qty": 900.0, "moq": 50.0,
     "delivery_days": 6, "quality_grade": "Commercial", "weight_per_unit": 1.0, "is_unique": 0},
    {"sku": "STL-PLP-6MM", "supplier_id": "S4", "category_id": 2,
     "product_name": "Plain Steel Plate 6mm",
     "spec_json": json.dumps({"grade": "Mild Steel", "thickness_mm": 6, "type": "Plate"}),
     "unit": "kg", "price": 78.0, "stock_qty": 800.0, "moq": 50.0,
     "delivery_days": 5, "quality_grade": "Commercial", "weight_per_unit": 1.0, "is_unique": 1},
    {"sku": "PKG-CTN-5PLY", "supplier_id": "S4", "category_id": 5,
     "product_name": "Corrugated Carton 5-ply",
     "spec_json": json.dumps({"ply": 5, "size_cm": "30x20x15", "type": "Carton Box"}),
     "unit": "pcs", "price": 16.0, "stock_qty": 1100.0, "moq": 100.0,
     "delivery_days": 2, "quality_grade": "Commercial", "weight_per_unit": 0.3, "is_unique": 0},
    {"sku": "PKG-WOV-BAG", "supplier_id": "S4", "category_id": 5,
     "product_name": "Woven Poly Bag",
     "spec_json": json.dumps({"material": "PP Woven", "size_cm": "50x80", "type": "Bag"}),
     "unit": "pcs", "price": 12.0, "stock_qty": 2000.0, "moq": 100.0,
     "delivery_days": 2, "quality_grade": "Commercial", "weight_per_unit": 0.08, "is_unique": 1},
    {"sku": "ALU-SHT-2MM", "supplier_id": "S4", "category_id": 2,
     "product_name": "Aluminum Sheet 2mm",
     "spec_json": json.dumps({"grade": "1050", "thickness_mm": 2, "type": "Sheet"}),
     "unit": "kg", "price": 310.0, "stock_qty": 200.0, "moq": 20.0,
     "delivery_days": 5, "quality_grade": "Commercial", "weight_per_unit": 1.0, "is_unique": 1},
    {"sku": "PKG-TAPE-2IN", "supplier_id": "S4", "category_id": 5,
     "product_name": "Packing Tape 2 inch",
     "spec_json": json.dumps({"width_mm": 50, "length_m": 50, "type": "BOPP Tape"}),
     "unit": "roll", "price": 25.0, "stock_qty": 300.0, "moq": 10.0,
     "delivery_days": 2, "quality_grade": "Commercial", "weight_per_unit": 0.4, "is_unique": 1},

    # ===== S5: Wood and timber + Hardware and fittings + Finishing materials =====
    {"sku": "PLY-COM-18MM", "supplier_id": "S5", "category_id": 1,
     "product_name": "Commercial Grade Plywood 18mm",
     "spec_json": json.dumps({"grade": "Commercial", "thickness_mm": 18, "size": "8x4 ft"}),
     "unit": "sheet", "price": 1720.0, "stock_qty": 250.0, "moq": 10.0,
     "delivery_days": 7, "quality_grade": "Commercial", "weight_per_unit": 22.0, "is_unique": 0},
    {"sku": "PLY-BWR-19MM", "supplier_id": "S5", "category_id": 1,
     "product_name": "Boiling Water Resistant Plywood 19mm",
     "spec_json": json.dumps({"grade": "BWR", "thickness_mm": 19, "size": "8x4 ft"}),
     "unit": "sheet", "price": 1850.0, "stock_qty": 100.0, "moq": 10.0,
     "delivery_days": 6, "quality_grade": "Premium", "weight_per_unit": 25.0, "is_unique": 1},
    {"sku": "HRD-HNG-4IN", "supplier_id": "S5", "category_id": 3,
     "product_name": "Brass Hinges 4 inch",
     "spec_json": json.dumps({"material": "Brass", "size_in": 4, "type": "Butt Hinge"}),
     "unit": "pcs", "price": 52.0, "stock_qty": 300.0, "moq": 20.0,
     "delivery_days": 4, "quality_grade": "Premium", "weight_per_unit": 0.05, "is_unique": 0},
    {"sku": "HRD-SCR-50MM", "supplier_id": "S5", "category_id": 3,
     "product_name": "Wood Screws 50mm",
     "spec_json": json.dumps({"material": "Steel", "length_mm": 50, "type": "Wood Screw"}),
     "unit": "box", "price": 130.0, "stock_qty": 150.0, "moq": 5.0,
     "delivery_days": 4, "quality_grade": "Commercial", "weight_per_unit": 0.5, "is_unique": 0},
    {"sku": "FIN-VAR-1L", "supplier_id": "S5", "category_id": 4,
     "product_name": "Clear Varnish 1L",
     "spec_json": json.dumps({"type": "Clear Varnish", "volume_l": 1, "finish": "Gloss"}),
     "unit": "liter", "price": 295.0, "stock_qty": 90.0, "moq": 5.0,
     "delivery_days": 5, "quality_grade": "Commercial", "weight_per_unit": 1.0, "is_unique": 0},
    {"sku": "FIN-PNT-EMU", "supplier_id": "S5", "category_id": 4,
     "product_name": "Emulsion Paint 5L",
     "spec_json": json.dumps({"type": "Emulsion", "volume_l": 5, "finish": "Matte"}),
     "unit": "liter", "price": 230.0, "stock_qty": 70.0, "moq": 5.0,
     "delivery_days": 6, "quality_grade": "Commercial", "weight_per_unit": 5.5, "is_unique": 0},

    # ===== S6: Metal materials + Finishing materials + Packaging materials =====
    {"sku": "STL-TMT-12MM", "supplier_id": "S6", "category_id": 2,
     "product_name": "TMT Steel Bar 12mm",
     "spec_json": json.dumps({"grade": "Fe500", "diameter_mm": 12, "type": "TMT Bar"}),
     "unit": "kg", "price": 71.0, "stock_qty": 5000.0, "moq": 50.0,
     "delivery_days": 2, "quality_grade": "Commercial", "weight_per_unit": 1.0, "is_unique": 0},
    {"sku": "STL-ANG-40MM", "supplier_id": "S6", "category_id": 2,
     "product_name": "Angle Iron 40mm",
     "spec_json": json.dumps({"grade": "Mild Steel", "size_mm": "40x40x5", "type": "Angle"}),
     "unit": "kg", "price": 75.0, "stock_qty": 1000.0, "moq": 50.0,
     "delivery_days": 3, "quality_grade": "Commercial", "weight_per_unit": 1.0, "is_unique": 0},
    {"sku": "FIN-VAR-1L", "supplier_id": "S6", "category_id": 4,
     "product_name": "Clear Varnish 1L",
     "spec_json": json.dumps({"type": "Clear Varnish", "volume_l": 1, "finish": "Gloss"}),
     "unit": "liter", "price": 270.0, "stock_qty": 100.0, "moq": 5.0,
     "delivery_days": 4, "quality_grade": "Commercial", "weight_per_unit": 1.0, "is_unique": 0},
    {"sku": "FIN-PNT-EMU", "supplier_id": "S6", "category_id": 4,
     "product_name": "Emulsion Paint 5L",
     "spec_json": json.dumps({"type": "Emulsion", "volume_l": 5, "finish": "Matte"}),
     "unit": "liter", "price": 225.0, "stock_qty": 60.0, "moq": 5.0,
     "delivery_days": 5, "quality_grade": "Commercial", "weight_per_unit": 5.5, "is_unique": 0},
    {"sku": "PKG-CTN-5PLY", "supplier_id": "S6", "category_id": 5,
     "product_name": "Corrugated Carton 5-ply",
     "spec_json": json.dumps({"ply": 5, "size_cm": "30x20x15", "type": "Carton Box"}),
     "unit": "pcs", "price": 17.0, "stock_qty": 900.0, "moq": 100.0,
     "delivery_days": 3, "quality_grade": "Commercial", "weight_per_unit": 0.3, "is_unique": 0},
    {"sku": "FIN-LAC-1L", "supplier_id": "S6", "category_id": 4,
     "product_name": "Lacquer 1L",
     "spec_json": json.dumps({"type": "Lacquer", "volume_l": 1, "finish": "Gloss"}),
     "unit": "liter", "price": 340.0, "stock_qty": 50.0, "moq": 5.0,
     "delivery_days": 5, "quality_grade": "Premium", "weight_per_unit": 1.0, "is_unique": 1},
]


def init_database():
    """Create the database from schema.sql and populate with seed data."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(str(DB_PATH))
    conn.execute("PRAGMA foreign_keys = ON")

    # Apply schema
    schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
    conn.executescript(schema_sql)

    # Add new columns to existing databases (ALTER TABLE is idempotent-ish via try/except)
    for alter_sql in [
        "ALTER TABLE rfq ADD COLUMN total_cost REAL DEFAULT 0",
        "ALTER TABLE rfq ADD COLUMN recommended_supplier_id TEXT",
        "ALTER TABLE rfq ADD COLUMN reason TEXT",
    ]:
        try:
            conn.execute(alter_sql)
        except sqlite3.OperationalError:
            # Column already exists, skip
            pass
    conn.commit()

    # Insert suppliers
    for s in SUPPLIERS:
        conn.execute(
            """INSERT OR REPLACE INTO suppliers
               (supplier_id, name, location, reliability_score, on_time_rate)
               VALUES (?, ?, ?, ?, ?)""",
            (s["supplier_id"], s["name"], s["location"],
             s["reliability_score"], s["on_time_rate"]),
        )

    # Insert categories
    for c in CATEGORIES:
        conn.execute(
            """INSERT OR REPLACE INTO categories
               (category_id, name, keywords)
               VALUES (?, ?, ?)""",
            (c["category_id"], c["name"], c["keywords"]),
        )

    # Insert catalogue entries
    for item in CATALOGUE:
        conn.execute(
            """INSERT OR REPLACE INTO catalogue
               (sku, supplier_id, category_id, product_name, spec_json,
                unit, price, stock_qty, moq, delivery_days, quality_grade,
                weight_per_unit, is_unique)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (item["sku"], item["supplier_id"], item["category_id"],
             item["product_name"], item["spec_json"], item["unit"],
             item["price"], item["stock_qty"], item["moq"],
             item["delivery_days"], item["quality_grade"],
             item["weight_per_unit"], item["is_unique"]),
        )

    conn.commit()
    conn.close()

    print(f"Database initialized at: {DB_PATH}")
    print(f"Suppliers: {len(SUPPLIERS)}")
    print(f"Categories: {len(CATEGORIES)}")
    print(f"Catalogue entries: {len(CATALOGUE)}")

    # Verify per-supplier counts
    conn = sqlite3.connect(str(DB_PATH))
    for s in SUPPLIERS:
        count = conn.execute(
            "SELECT COUNT(*) FROM catalogue WHERE supplier_id = ?",
            (s["supplier_id"],),
        ).fetchone()[0]
        print(f"  {s['supplier_id']} ({s['name']}): {count} products")
    # Verify category coverage
    print("\nCategory coverage:")
    for c in CATEGORIES:
        suppliers = conn.execute(
            """SELECT COUNT(DISTINCT supplier_id) FROM catalogue WHERE category_id = ?""",
            (c["category_id"],),
        ).fetchone()[0]
        print(f"  {c['name']}: {suppliers} suppliers")
    conn.close()


if __name__ == "__main__":
    init_database()
