"""Regenerates seed/categories.json and seed/products.csv (same output every run).

Usage: python seed/generate.py seed
"""
import csv, json, random, re, sys
from pathlib import Path

out = Path(sys.argv[1])
rng = random.Random(42)

CATS = [
    ("Electronics", "Phones, audio and computing", [("Mobiles", "Smartphones and accessories"), ("Audio", "Headphones and speakers"), ("Computing", "Laptops and peripherals")]),
    ("Clothing", "Everyday and festive wear", [("Men", "Menswear"), ("Women", "Womenswear")]),
    ("Books", "Stories and knowledge", [("Fiction", "Novels and short stories"), ("Non-fiction", "Biography, science and more")]),
    ("Home & Kitchen", "Cook, store and decorate", [("Cookware", "Pots, pans and tools"), ("Decor", "Lamps, cushions and art")]),
    ("Beauty", "Skincare and makeup", [("Skincare", None), ("Makeup", None)]),
    ("Sports", "Fitness and outdoors", [("Fitness", "Gym and yoga"), ("Outdoor", "Cycling, hiking and cricket")]),
    ("Toys", "Play and learn", [("Board Games", None), ("Building Sets", None)]),
    ("Grocery", "Pantry staples", [("Snacks", None), ("Beverages", "Tea, coffee and drinks")]),
    ("Health", "Wellness essentials", [("Supplements", None), ("Personal Care", None)]),
    ("Stationery", "Write, draw and organise", [("Notebooks", None), ("Writing", "Pens and pencils")]),
]

def slug(s): return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")

categories = []
for i, (name, desc, subs) in enumerate(CATS):
    categories.append({"name": name, "slug": slug(name), "description": desc, "parent": None, "display_order": i})
    for j, (sname, sdesc) in enumerate(subs):
        categories.append({"name": sname, "slug": f"{slug(name)}-{slug(sname)}", "description": sdesc, "parent": slug(name), "display_order": j})
(out / "categories.json").write_text(json.dumps(categories, indent=2) + "\n")

# (subcategory slug, brand, name, base price, variant style)
P = [
 ("electronics-mobiles","Voltix","Voltix Nova 5G Smartphone",18999,"storage"),
 ("electronics-mobiles","Voltix","Voltix Lite 4G Smartphone",9499,"color"),
 ("electronics-mobiles","Kiran","Kiran 20W Fast Charger",899,"single"),
 ("electronics-audio","Sonora","Sonora Wireless Earbuds",2499,"color"),
 ("electronics-audio","Sonora","Sonora Over-Ear Headphones",4999,"color"),
 ("electronics-audio","Taal","Taal Bluetooth Speaker",1799,"color"),
 ("electronics-computing","Pixelon","Pixelon 14-inch Laptop",45990,"storage"),
 ("electronics-computing","Pixelon","Pixelon Wireless Mouse",649,"single"),
 ("clothing-men","Khadiwala","Cotton Kurta",1299,"apparel"),
 ("clothing-men","UrbanThread","Slim Fit Chinos",1599,"apparel"),
 ("clothing-men","UrbanThread","Crew Neck T-Shirt",499,"apparel"),
 ("clothing-women","Rangoli","Printed Cotton Saree",2199,"color"),
 ("clothing-women","Rangoli","Anarkali Kurti",1899,"apparel"),
 ("clothing-women","UrbanThread","High-Rise Denim Jeans",1799,"apparel"),
 ("books-fiction","Pustak Press","The Monsoon Letters",399,"format"),
 ("books-fiction","Pustak Press","Shadows of Hampi",349,"format"),
 ("books-fiction","Kathaa","A Train to Shimla",299,"format"),
 ("books-non-fiction","Kathaa","Data Engineering from Scratch",699,"format"),
 ("books-non-fiction","Pustak Press","The Spice Route: A History",549,"format"),
 ("books-non-fiction","Kathaa","Mindful Mornings",249,"format"),
 ("home-kitchen-cookware","Tawa & Co","Cast Iron Tawa",1199,"size"),
 ("home-kitchen-cookware","Tawa & Co","Pressure Cooker",1899,"size"),
 ("home-kitchen-cookware","Rasoi","Non-Stick Kadai",999,"size"),
 ("home-kitchen-decor","Diya Living","Brass Table Lamp",2499,"single"),
 ("home-kitchen-decor","Diya Living","Block Print Cushion Cover",399,"color"),
 ("home-kitchen-decor","Rasoi","Terracotta Planter Set",699,"single"),
 ("beauty-skincare","Neem Naturals","Neem Face Wash",199,"size"),
 ("beauty-skincare","Kesar Glow","Saffron Night Cream",599,"single"),
 ("beauty-skincare","Neem Naturals","Aloe Vera Gel",249,"size"),
 ("beauty-makeup","Kesar Glow","Matte Lipstick",449,"shade"),
 ("beauty-makeup","Kesar Glow","Kajal Eyeliner",199,"single"),
 ("beauty-makeup","Shringar","Compact Powder",349,"shade"),
 ("sports-fitness","FitDesi","Yoga Mat 6mm",899,"color"),
 ("sports-fitness","FitDesi","Adjustable Dumbbells",2999,"single"),
 ("sports-fitness","FitDesi","Resistance Bands Set",599,"single"),
 ("sports-outdoor","Pahad Gear","Trekking Backpack 40L",2499,"color"),
 ("sports-outdoor","Willow Works","Kashmir Willow Cricket Bat",1999,"size"),
 ("sports-outdoor","Pahad Gear","Insulated Water Bottle",699,"color"),
 ("toys-board-games","Khel Ghar","Ludo and Snakes Board",299,"single"),
 ("toys-board-games","Khel Ghar","Carrom Board",1499,"size"),
 ("toys-board-games","Chaupar","Strategy Card Game",599,"single"),
 ("toys-building-sets","Bricktown","City Builder Blocks 500pc",1999,"single"),
 ("toys-building-sets","Bricktown","Rocket Launch Set",1299,"single"),
 ("toys-building-sets","Chaupar","Wooden Stacking Blocks",549,"single"),
 ("grocery-snacks","Swaad","Roasted Makhana",199,"pack"),
 ("grocery-snacks","Swaad","Masala Peanuts",99,"pack"),
 ("grocery-snacks","Crunch Kitchen","Banana Chips",149,"pack"),
 ("grocery-beverages","Chai Bagan","Assam CTC Tea",299,"pack"),
 ("grocery-beverages","Bean Bazaar","Filter Coffee Powder",399,"pack"),
 ("grocery-beverages","Chai Bagan","Masala Chai Blend",249,"pack"),
 ("health-supplements","AyurRoot","Ashwagandha Capsules",449,"pack"),
 ("health-supplements","VitaPlus","Multivitamin Tablets",599,"pack"),
 ("health-supplements","VitaPlus","Whey Protein",2199,"flavour"),
 ("health-personal-care","Neem Naturals","Herbal Toothpaste",99,"pack"),
 ("health-personal-care","AyurRoot","Ayurvedic Hair Oil",249,"size"),
 ("health-personal-care","VitaPlus","Digital Thermometer",299,"single"),
 ("stationery-notebooks","Kagaz","A5 Ruled Notebook",149,"pack"),
 ("stationery-notebooks","Kagaz","Hardbound Journal",399,"color"),
 ("stationery-notebooks","Likhit","Sketchbook A4",299,"single"),
 ("stationery-writing","Likhit","Gel Pen Set",199,"pack"),
 ("stationery-writing","Likhit","Fountain Pen",749,"color"),
 ("stationery-writing","Kagaz","Graphite Pencils (12)",120,"single"),
]

STYLES = {
 "storage": [("color","Black"),("color","Blue")], # combined with storage below
 "color": ["Black","Blue","Red","Green","White"],
 "apparel": None,
 "format": ["Paperback","Hardcover"],
 "size": ["Small","Medium","Large"],
 "shade": ["Ruby","Coral","Nude","Berry"],
 "pack": ["Pack of 1","Pack of 3"],
 "flavour": ["Chocolate","Vanilla","Unflavoured"],
}

def r2(x): return f"{round(x/10)*10 - 1 if x > 50 else x:.2f}"

def stock():
    roll = rng.random()
    if roll < 0.08: return 0
    if roll < 0.25: return rng.randint(1, 9)
    return rng.randint(12, 150)

SHORT = {"electronics":"Reliable everyday tech with a one-year warranty.","clothing":"Comfortable fit in breathable fabric.","books":"A well-loved read, printed on quality paper.","home-kitchen":"Built for Indian kitchens and homes.","beauty":"Gentle formula, dermatologically tested.","sports":"Made for regular training and the outdoors.","toys":"Hours of fun for the whole family.","grocery":"Fresh, sealed for flavour.","health":"Part of a balanced daily routine.","stationery":"Smooth to write on, built to last."}

rows = []
for n, (cat, brand, name, price, style) in enumerate(P, 1):
    sku = f"RH-{n:04d}"
    top = cat.split("-")[0] if not cat.startswith("home-kitchen") else "home-kitchen"
    sale_price = sale_start = sale_end = ""
    roll = rng.random()
    if roll < 0.25:   # running sale
        sale_price = r2(price * rng.choice([0.7, 0.8, 0.85, 0.9])); sale_start = "2026-12-01T00:00:00"; sale_end = "2027-03-31T18:29:59"
    elif roll < 0.30: # sale that already ended
        sale_price = r2(price * 0.75); sale_start = "2026-11-01T00:00:00"; sale_end = "2026-11-30T18:29:59"
    elif roll < 0.33: # sale that has not started (Republic Day)
        sale_price = r2(price * 0.8); sale_start = "2027-01-25T18:30:00"; sale_end = "2027-01-28T18:29:59"
    desc = "" if rng.random() < 0.1 else f"{name} from {brand}. {SHORT[top]} Ships across India; easy 7-day returns."
    product = {
        "product_sku": sku, "product_name": name, "category_slug": cat, "brand": brand,
        "base_price": f"{price:.2f}", "sale_price": sale_price, "sale_start": sale_start, "sale_end": sale_end,
        "short_description": SHORT[top], "description": desc,
        "weight_grams": rng.choice([100, 250, 500, 800, 1200, 2000]),
        "tags": "|".join(sorted({top, brand.lower(), *name.lower().split()[:2]})),
        "is_featured": "true" if rng.random() < 0.15 else "false",
    }
    variants = []
    if style == "single":
        variants.append(("Standard", {}, ""))
    elif style == "storage":
        for gb, extra in (("128 GB", 0), ("256 GB", 0.15)):
            for colour in ("Black", "Blue"):
                variants.append((f"{colour} / {gb}", {"color": colour, "storage": gb}, r2(price * (1 + extra)) if extra else ""))
    elif style == "apparel":
        for colour in rng.sample(["Black", "Navy", "White", "Olive", "Maroon"], 2):
            for size in ("S", "M", "L", "XL"):
                variants.append((f"{colour} / {size}", {"color": colour, "size": size}, ""))
    else:
        key = {"color": "color", "format": "format", "size": "size", "shade": "shade", "pack": "pack", "flavour": "flavour"}[style]
        values = STYLES[style][:3] if style == "color" else STYLES[style]
        for i, v in enumerate(values):
            override = ""
            if style in ("format", "size", "pack") and i:
                override = r2(price * (1 + 0.6 * i)) if style != "pack" else r2(price * 2.7)
            variants.append((v, {key: v}, override))
    for i, (vname, attrs, override) in enumerate(variants, 1):
        rows.append(product | {
            "variant_sku": f"{sku}-{i:02d}", "variant_name": vname,
            "attributes": json.dumps(attrs), "price_override": override,
            "stock": stock(), "low_stock_threshold": 10,
        })

with (out / "products.csv").open("w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0]))
    w.writeheader(); w.writerows(rows)
print(len(categories), "categories,", len(P), "products,", len(rows), "variants")
