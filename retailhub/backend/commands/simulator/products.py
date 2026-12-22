"""Grow the catalogue to the size the brief asks for (200+ products, 10+ categories).

New products go into the existing leaf categories, with made-up brands, 1-6 variants
and starting stock logged through adjust_stock. About 15% have no description
(messy on purpose). Their SKUs start with RH-S so they are easy to tell apart.
"""

import random
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select

from app.models import Category, ChangeType, Product, ProductImage, ProductVariant, ReferenceType
from app.services.inventory import adjust_stock
from app.utils.text import slugify
from commands.simulator.clock import at

# leaf category slug: (brands, [(item, min price, max price, variant style)], modifiers)
VOCAB: dict[str, tuple[list[str], list[tuple[str, int, int, str]], list[str]]] = {
    "electronics-mobiles": (["Voltix", "Kiran", "Nimbus"], [("Smartphone", 7999, 29999, "storage"), ("Power Bank", 799, 2499, "color"), ("Phone Case", 199, 699, "color"), ("USB-C Cable", 149, 499, "single")], ["Neo", "Max", "Prime", "Air", "Pro", "Lite"]),
    "electronics-audio": (["Sonora", "Taal", "Dhwani"], [("Neckband Earphones", 699, 1999, "color"), ("Soundbar", 2999, 8999, "single"), ("Party Speaker", 1999, 6999, "single"), ("Wired Earphones", 199, 799, "color")], ["Bass", "Beat", "Studio", "Pulse", "Echo", "Wave"]),
    "electronics-computing": (["Pixelon", "Datum", "Byte & Co"], [("Mechanical Keyboard", 1999, 5999, "single"), ("Laptop Stand", 699, 1999, "color"), ("Webcam", 1299, 3999, "single"), ("SSD 512GB", 2999, 5499, "single"), ("Laptop Sleeve", 399, 1199, "color")], ["Swift", "Edge", "Core", "Flex", "Ultra", "One"]),
    "clothing-men": (["Khadiwala", "UrbanThread", "Desi Denim"], [("Linen Shirt", 999, 2199, "apparel"), ("Nehru Jacket", 1499, 3499, "apparel"), ("Track Pants", 599, 1299, "apparel"), ("Polo T-Shirt", 499, 999, "apparel")], ["Classic", "Regular Fit", "Everyday", "Festive", "Summer", "Comfort"]),
    "clothing-women": (["Rangoli", "UrbanThread", "Phulkari"], [("Kurta Set", 1299, 3499, "apparel"), ("Palazzo Pants", 599, 1299, "apparel"), ("Dupatta", 399, 1199, "color"), ("Silk Saree", 2999, 8999, "color")], ["Printed", "Embroidered", "Handloom", "Festive", "Floral", "Chikankari"]),
    "books-fiction": (["Pustak Press", "Kathaa", "Lekh Books"], [("Novel", 249, 599, "format"), ("Short Stories", 199, 449, "format"), ("Mystery", 249, 499, "format")], ["The Last Monsoon", "Letters from Leh", "A House in Kochi", "Midnight in Jaipur", "The Tea Garden", "Rivers of Ganga", "The Banyan Secret", "Kites over Ahmedabad"]),
    "books-non-fiction": (["Kathaa", "Pustak Press", "Gyaan"], [("Guide", 299, 899, "format"), ("Biography", 349, 799, "format"), ("Cookbook", 399, 999, "format")], ["Python for Analysts", "Indian Street Food", "Startups in Bharat", "Yoga for Beginners", "Personal Finance", "SQL in a Weekend", "Monuments of India", "The Spice Atlas"]),
    "home-kitchen-cookware": (["Tawa & Co", "Rasoi", "Handi House"], [("Steel Kadai", 699, 1999, "size"), ("Idli Maker", 499, 1299, "size"), ("Masala Box", 399, 999, "single"), ("Mixer Grinder", 2499, 5999, "single"), ("Casserole Set", 599, 1499, "single")], ["Classic", "Tri-Ply", "Premium", "Everyday", "Heritage", "Smart"]),
    "home-kitchen-decor": (["Diya Living", "Rang Mahal", "Jharokha"], [("Wall Clock", 699, 2499, "single"), ("Diya Set", 199, 799, "pack"), ("Bedsheet", 799, 2499, "color"), ("Photo Frame", 299, 999, "color"), ("Curtains", 899, 2499, "color")], ["Jaipuri", "Madhubani", "Warli", "Mughal", "Boho", "Minimal"]),
    "beauty-skincare": (["Neem Naturals", "Kesar Glow", "Haldi Co"], [("Sunscreen SPF 50", 299, 699, "size"), ("Face Serum", 399, 999, "single"), ("Ubtan Face Pack", 199, 499, "size"), ("Body Lotion", 249, 599, "size")], ["Vitamin C", "Rose", "Turmeric", "Aloe", "Sandal", "Kumkumadi"]),
    "beauty-makeup": (["Kesar Glow", "Shringar", "Mehendi Lab"], [("Liquid Lipstick", 299, 699, "shade"), ("Foundation", 399, 999, "shade"), ("Nail Polish", 99, 299, "shade"), ("Eyeshadow Palette", 499, 1299, "single")], ["Matte", "Velvet", "Glossy", "Long Wear", "Waterproof", "Bridal"]),
    "sports-fitness": (["FitDesi", "Akhada", "Prana"], [("Skipping Rope", 199, 499, "single"), ("Kettlebell", 899, 2499, "size"), ("Gym Gloves", 299, 699, "apparel"), ("Foam Roller", 499, 1199, "color")], ["Pro", "Grip", "Home", "Studio", "Power", "Flex"]),
    "sports-outdoor": (["Pahad Gear", "Willow Works", "Raahi"], [("Cricket Ball", 199, 699, "pack"), ("Camping Tent", 2999, 7999, "single"), ("Cycling Helmet", 999, 2499, "color"), ("Badminton Racket", 699, 2499, "single")], ["Trail", "Summit", "Leather", "Club", "Tournament", "Explorer"]),
    "toys-board-games": (["Khel Ghar", "Chaupar", "Pachisi"], [("Chess Set", 299, 1299, "single"), ("Trivia Game", 499, 999, "single"), ("Jigsaw Puzzle 1000pc", 399, 899, "single")], ["Royal", "Travel", "Family", "Classic", "Deluxe", "Junior"]),
    "toys-building-sets": (["Bricktown", "Chaupar", "Nirmaan"], [("Robot Kit", 1499, 3999, "single"), ("Train Set", 999, 2999, "single"), ("Magnetic Tiles", 1299, 2999, "single")], ["Space", "City", "Junior", "Creator", "Science", "Mega"]),
    "grocery-snacks": (["Swaad", "Crunch Kitchen", "Namkeen Wala"], [("Bhujia", 79, 249, "pack"), ("Khakhra", 99, 249, "pack"), ("Chikki", 99, 299, "pack"), ("Trail Mix", 199, 499, "pack")], ["Classic", "Masala", "Jaggery", "Peri Peri", "Methi", "Homestyle"]),
    "grocery-beverages": (["Chai Bagan", "Bean Bazaar", "Sharbat Co"], [("Green Tea", 199, 499, "pack"), ("Instant Coffee", 249, 599, "pack"), ("Rose Sharbat", 149, 349, "pack"), ("Kahwa", 249, 599, "pack")], ["Darjeeling", "Nilgiri", "Kashmiri", "Coorg", "Tulsi", "Elaichi"]),
    "health-supplements": (["AyurRoot", "VitaPlus", "Sattva"], [("Vitamin D3", 299, 699, "pack"), ("Omega 3", 499, 1199, "pack"), ("Chyawanprash", 249, 599, "size"), ("Protein Bar", 499, 999, "flavour")], ["Daily", "Immunity", "Active", "Gold", "Plus", "Kids"]),
    "health-personal-care": (["Neem Naturals", "AyurRoot", "Shuddhi"], [("Shampoo", 199, 499, "size"), ("Beard Oil", 249, 599, "single"), ("Hand Wash", 99, 249, "pack"), ("Electric Toothbrush", 999, 2999, "color")], ["Herbal", "Neem", "Charcoal", "Bhringraj", "Onion", "Sensitive"]),
    "stationery-notebooks": (["Kagaz", "Likhit", "Pothi"], [("Spiral Notebook", 99, 299, "pack"), ("Planner 2027", 399, 899, "color"), ("Sticky Notes", 99, 249, "pack")], ["Classic", "Dotted", "Kraft", "Pocket", "Executive", "Student"]),
    "stationery-writing": (["Likhit", "Kagaz", "Kalam"], [("Ballpoint Pens", 99, 299, "pack"), ("Calligraphy Set", 399, 999, "single"), ("Highlighters", 149, 349, "pack"), ("Colour Pencils", 149, 499, "pack")], ["Smooth", "Fine Tip", "Classic", "Pastel", "Artist", "Office"]),
}
GENERIC = (["Bharat Basics", "Desi Goods"], [("Essentials Pack", 199, 999, "single")], ["Classic", "Value", "Premium"])
VALUES = {
    "color": ("color", ["Black", "Blue", "Red", "Green", "White", "Grey"]),
    "format": ("format", ["Paperback", "Hardcover", "Kindle Edition"]),
    "size": ("size", ["Small", "Medium", "Large"]),
    "shade": ("shade", ["Ruby", "Coral", "Nude", "Berry", "Plum"]),
    "pack": ("pack", ["Pack of 1", "Pack of 3", "Pack of 6"]),
    "flavour": ("flavour", ["Chocolate", "Peanut Butter", "Coffee"]),
}
NO_DESCRIPTION = 0.15


def price(value: float) -> Decimal:
    """Shop-style prices: 1,299 rather than 1,284."""
    return Decimal(max(49, round(value / 100) * 100 - 1 if value > 300 else round(value / 10) * 10 - 1))


def variants_for(rng: random.Random, style: str, base: Decimal) -> list[tuple[str, dict, Decimal | None]]:
    if style == "single":
        return [("Standard", {}, None)]
    if style == "storage":
        return [(f"{c} / {gb}", {"color": c, "storage": gb}, price(float(base) * 1.18) if gb == "256 GB" else None)
                for gb in ("128 GB", "256 GB") for c in rng.sample(["Black", "Blue", "Silver"], 2)]
    if style == "apparel":
        return [(f"{c} / {s}", {"color": c, "size": s}, None)
                for c in rng.sample(["Black", "Navy", "White", "Olive", "Maroon", "Mustard"], 2) for s in ("S", "M", "L", "XL")]
    key, values = VALUES[style]
    chosen = values[: rng.randint(2, len(values))]
    out = []
    for i, value in enumerate(chosen):
        extra = None
        if style in ("size", "pack", "format") and i:
            extra = price(float(base) * (1 + 0.55 * i) if style != "pack" else float(base) * (2.6 if i == 1 else 5))
        out.append((value, {key: value}, extra))
    return out


async def top_up(rng: random.Random, target: int, seller_id: int, before: datetime) -> int:
    """Add products until there are `target` active ones. Created over the 6 months before `before`."""
    async with at(before) as session:
        existing = await session.scalar(select(func.count()).select_from(Product).where(Product.is_active)) or 0
        categories = list(await session.scalars(select(Category).where(Category.is_active)))
        names = set(await session.scalars(select(Product.name)))
        skus = set(await session.scalars(select(Product.sku)))
    parents = {c.parent_id for c in categories}
    leaves = [c for c in categories if c.id not in parents]
    if existing >= target or not leaves:
        return 0
    created = 0
    serial = 1
    while existing + created < target:
        category = rng.choice(leaves)
        brands, items, modifiers = VOCAB.get(category.slug, GENERIC)
        item, low, high, style = rng.choice(items)
        brand, modifier = rng.choice(brands), rng.choice(modifiers)
        name = f"{modifier}: {item}" if category.slug.startswith("books") else f"{brand} {modifier} {item}"
        if name in names:
            continue
        while f"RH-S{serial:04d}" in skus:
            serial += 1
        sku = f"RH-S{serial:04d}"
        names.add(name)
        skus.add(sku)
        when = before - timedelta(days=rng.uniform(1, 180), minutes=rng.uniform(0, 600))
        base = price(rng.uniform(low, high))
        async with at(when) as session:
            slug = base_slug = slugify(name)
            n = 2
            while await session.scalar(select(Product.id).where(Product.slug == slug)):
                slug, n = f"{base_slug}-{n}", n + 1
            describe = rng.random() >= NO_DESCRIPTION
            product = Product(
                seller_id=seller_id, category_id=category.id, sku=sku, name=name, slug=slug, brand=brand,
                description=(f"{name}. Carefully made by {brand} and loved by customers across India. "
                             f"Easy 7-day returns.") if describe else None,
                short_description=None if rng.random() < 0.05 else f"{modifier} {item.lower()} from {brand}.",
                base_price=base, weight_grams=rng.choice([None, 100, 250, 500, 900, 1500, 3000]),
                tags=sorted({category.slug.split("-")[0], brand.lower(), item.split()[0].lower()}),
                is_featured=rng.random() < 0.08,
            )
            session.add(product)
            await session.flush()
            session.add(ProductImage(product_id=product.id, image_url=f"/api/v1/images/placeholder/{sku}/1.svg",
                                     alt_text=name, display_order=1, is_primary=True))
            for i, (vname, attrs, override) in enumerate(variants_for(rng, style, base), 1):
                variant = ProductVariant(product_id=product.id, sku=f"{sku}-{i:02d}", name=vname, attributes=attrs,
                                         price_override=override, low_stock_threshold=10)
                session.add(variant)
                await session.flush()
                stock = 0 if rng.random() < 0.05 else rng.randint(15, 140)
                if stock:
                    await adjust_stock(session, variant.id, stock, ChangeType.RESTOCK, ReferenceType.SYSTEM,
                                       notes="opening stock")
            await session.commit()
        created += 1
    return created
