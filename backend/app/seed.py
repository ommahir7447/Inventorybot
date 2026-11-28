"""Seed the catalogue with common kirana items.

PLACEHOLDER DATA: prices and stock are rough samples. Replace with a real
local shop's list (Week 2 task) — keep the aliases, add the shop's own words.

Run:  python -m app.seed
"""

from sqlalchemy import select

from app.db import SessionLocal
from app.models import MovementReason, Product, StockMovement, Unit

# (name, unit, price in rupees per unit, opening stock, reorder level, aliases)
PRODUCTS: list[tuple[str, Unit, float, float, float, list[str]]] = [
    ("Aashirvaad Atta", Unit.kg, 56, 50, 10, ["atta", "aata", "ata", "gehu atta", "आटा", "aashirvad"]),
    ("Basmati Rice", Unit.kg, 120, 30, 5, ["basmati", "basmati chawal", "बासमती"]),
    ("Sona Masoori Rice", Unit.kg, 62, 40, 10, ["rice", "chawal", "chaval", "चावल"]),
    ("Toor Dal", Unit.kg, 160, 20, 5, ["toor", "tur dal", "arhar dal", "arhar", "तूर दाल", "अरहर"]),
    ("Moong Dal", Unit.kg, 130, 15, 4, ["moong", "mung dal", "मूंग दाल"]),
    ("Chana Dal", Unit.kg, 95, 15, 4, ["chana dal", "चना दाल"]),
    ("Masoor Dal", Unit.kg, 110, 15, 4, ["masoor", "masur dal", "मसूर दाल"]),
    ("Kabuli Chana", Unit.kg, 140, 10, 3, ["chole", "chhole", "kabuli chana", "छोले"]),
    ("Rajma", Unit.kg, 150, 10, 3, ["rajma", "kidney beans", "राजमा"]),
    ("Sugar", Unit.kg, 45, 50, 10, ["sugar", "cheeni", "chini", "shakkar", "चीनी"]),
    ("Tata Salt 1kg", Unit.pcs, 28, 40, 10, ["salt", "namak", "tata namak", "नमक"]),
    ("Fortune Sunflower Oil 1L", Unit.pcs, 165, 25, 6, ["oil", "tel", "sunflower oil", "refined", "तेल"]),
    ("Fortune Mustard Oil 1L", Unit.pcs, 185, 15, 4, ["sarso tel", "sarson oil", "mustard oil", "सरसों तेल"]),
    ("Amul Ghee 1L", Unit.pcs, 650, 10, 3, ["ghee", "ghi", "amul ghee", "घी"]),
    ("Amul Butter 100g", Unit.pcs, 58, 30, 8, ["butter", "amul butter", "makhan", "मक्खन"]),
    ("Amul Butter 500g", Unit.pcs, 280, 10, 3, ["butter 500", "amul butter 500g"]),
    ("Amul Taaza Milk 500ml", Unit.pcs, 28, 60, 15, ["milk", "doodh", "dudh", "amul milk", "दूध"]),
    ("Amul Gold Milk 500ml", Unit.pcs, 34, 40, 10, ["gold milk", "full cream milk", "amul gold"]),
    ("Amul Dahi 400g", Unit.pcs, 35, 20, 5, ["dahi", "curd", "दही"]),
    ("Amul Paneer 200g", Unit.pcs, 90, 15, 4, ["paneer", "पनीर"]),
    ("Eggs", Unit.pcs, 7, 120, 30, ["egg", "eggs", "anda", "ande", "अंडा", "अंडे"]),
    ("Bread", Unit.pcs, 45, 20, 5, ["bread", "double roti", "pav", "ब्रेड"]),
    ("Maggi Noodles 70g", Unit.pcs, 14, 100, 24, ["maggi", "maggie", "noodles", "मैगी"]),
    ("Parle-G Biscuit", Unit.pcs, 10, 80, 20, ["parle g", "parleg", "biscuit", "बिस्कुट"]),
    ("Britannia Good Day", Unit.pcs, 30, 40, 10, ["good day", "goodday"]),
    ("Tata Tea Premium 250g", Unit.pcs, 140, 20, 5, ["tea", "chai patti", "chai", "tata tea", "चाय"]),
    ("Red Label Tea 250g", Unit.pcs, 150, 15, 4, ["red label", "brooke bond"]),
    ("Nescafe Classic 50g", Unit.pcs, 175, 10, 3, ["coffee", "nescafe", "कॉफी"]),
    ("Turmeric Powder", Unit.g, 0.3, 2000, 500, ["haldi", "turmeric", "हल्दी"]),
    ("Red Chilli Powder", Unit.g, 0.4, 2000, 500, ["mirchi", "lal mirch", "chilli powder", "लाल मिर्च"]),
    ("Coriander Powder", Unit.g, 0.3, 2000, 500, ["dhaniya powder", "dhania powder", "धनिया पाउडर"]),
    ("Jeera", Unit.g, 0.6, 2000, 400, ["jeera", "jira", "cumin", "जीरा"]),
    ("Garam Masala MDH 100g", Unit.pcs, 85, 15, 4, ["garam masala", "mdh", "गरम मसाला"]),
    ("Onion", Unit.kg, 40, 50, 10, ["onion", "pyaz", "pyaaz", "kanda", "प्याज"]),
    ("Potato", Unit.kg, 30, 60, 15, ["potato", "aloo", "alu", "batata", "आलू"]),
    ("Tomato", Unit.kg, 35, 30, 8, ["tomato", "tamatar", "टमाटर"]),
    ("Fresh Coriander", Unit.pcs, 10, 30, 8, ["dhaniya", "dhania", "coriander", "kothmir", "धनिया"]),
    ("Green Chilli", Unit.g, 0.08, 2000, 500, ["hari mirch", "green chilli", "mirchi hari", "हरी मिर्च"]),
    ("Ginger", Unit.g, 0.12, 2000, 400, ["adrak", "ginger", "अदरक"]),
    ("Garlic", Unit.g, 0.2, 2000, 400, ["lehsun", "lahsun", "garlic", "लहसुन"]),
    ("Poha", Unit.kg, 60, 15, 4, ["poha", "chivda", "पोहा"]),
    ("Suji", Unit.kg, 50, 15, 4, ["suji", "sooji", "rava", "semolina", "सूजी"]),
    ("Besan", Unit.kg, 90, 15, 4, ["besan", "gram flour", "बेसन"]),
    ("Maida", Unit.kg, 45, 15, 4, ["maida", "all purpose flour", "मैदा"]),
    ("Surf Excel 1kg", Unit.pcs, 140, 15, 4, ["surf", "surf excel", "detergent", "washing powder"]),
    ("Vim Bar", Unit.pcs, 20, 30, 8, ["vim", "vim bar", "bartan sabun"]),
    ("Lifebuoy Soap", Unit.pcs, 35, 30, 8, ["lifebuoy", "soap", "sabun", "साबुन"]),
    ("Colgate Toothpaste 100g", Unit.pcs, 60, 20, 5, ["colgate", "toothpaste", "manjan"]),
    ("Clinic Plus Shampoo Sachet", Unit.pcs, 2, 200, 50, ["shampoo", "clinic plus", "shampoo packet"]),
    ("Kissan Tomato Ketchup 500g", Unit.pcs, 120, 10, 3, ["ketchup", "sauce", "tomato sauce", "kissan"]),
]


def seed() -> int:
    db = SessionLocal()
    added = 0
    try:
        existing = set(db.scalars(select(Product.name)))
        for name, unit, price_rs, stock, reorder, aliases in PRODUCTS:
            if name in existing:
                continue
            p = Product(
                name=name,
                unit=unit,
                price_paise=round(price_rs * 100),
                stock_qty=0,
                reorder_level=reorder,
                aliases=aliases,
            )
            db.add(p)
            db.flush()
            # Opening stock goes through stock_movements like every other change
            db.add(StockMovement(product_id=p.id, change_qty=stock, reason=MovementReason.restock))
            p.stock_qty = stock
            added += 1
        db.commit()
    finally:
        db.close()
    return added


if __name__ == "__main__":
    print(f"Added {seed()} products")
