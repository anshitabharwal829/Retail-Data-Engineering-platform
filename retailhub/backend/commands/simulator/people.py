"""Shoppers: Indian names (Faker en_IN), addresses and wallets, with deliberate mess.

Messy on purpose (for the data pipeline to find and clean), rates from the brief:
- 5% of phone numbers in a wrong format (spaces, +91, 9 or 11 digits, "x.0" from Excel)
- 3% of emails with a typo in the domain (gmai.com, yaho.com, ...)
- city names in mixed case ("Mumbai", "mumbai", "MUMBAI")
- duplicate people: the same person signed up twice with a slightly different spelling
- 10-15% of addresses without address_line_2; some users without a phone

These rows are written directly, the way data from an older system would arrive;
the API itself would reject most of them.
"""

import random
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal

from faker import Faker
from sqlalchemy import insert, select

from app.models import Address, User, UserRole, Wallet

# (city, state, first three PIN digits, relative population weight)
CITIES = [
    ("Mumbai", "Maharashtra", "400", 14), ("Delhi", "Delhi", "110", 14), ("Bengaluru", "Karnataka", "560", 12),
    ("Hyderabad", "Telangana", "500", 9), ("Chennai", "Tamil Nadu", "600", 8), ("Kolkata", "West Bengal", "700", 8),
    ("Pune", "Maharashtra", "411", 7), ("Ahmedabad", "Gujarat", "380", 6), ("Jaipur", "Rajasthan", "302", 4),
    ("Lucknow", "Uttar Pradesh", "226", 4), ("Surat", "Gujarat", "395", 3), ("Kanpur", "Uttar Pradesh", "208", 2),
    ("Nagpur", "Maharashtra", "440", 2), ("Indore", "Madhya Pradesh", "452", 3), ("Bhopal", "Madhya Pradesh", "462", 2),
    ("Patna", "Bihar", "800", 2), ("Vadodara", "Gujarat", "390", 2), ("Ludhiana", "Punjab", "141", 2),
    ("Chandigarh", "Chandigarh", "160", 2), ("Kochi", "Kerala", "682", 3), ("Thiruvananthapuram", "Kerala", "695", 2),
    ("Coimbatore", "Tamil Nadu", "641", 2), ("Visakhapatnam", "Andhra Pradesh", "530", 2), ("Guwahati", "Assam", "781", 2),
    ("Bhubaneswar", "Odisha", "751", 2), ("Dehradun", "Uttarakhand", "248", 1), ("Mysuru", "Karnataka", "570", 1),
    ("Noida", "Uttar Pradesh", "201", 3), ("Gurugram", "Haryana", "122", 3), ("Nashik", "Maharashtra", "422", 1),
    ("Varanasi", "Uttar Pradesh", "221", 1), ("Amritsar", "Punjab", "143", 1), ("Raipur", "Chhattisgarh", "492", 1),
    ("Ranchi", "Jharkhand", "834", 1), ("Jodhpur", "Rajasthan", "342", 1), ("Madurai", "Tamil Nadu", "625", 1),
    ("Panaji", "Goa", "403", 1), ("Shimla", "Himachal Pradesh", "171", 1), ("Srinagar", "Jammu and Kashmir", "190", 1),
]
DOMAINS = {"gmail.com": 55, "yahoo.com": 14, "rediffmail.com": 10, "outlook.com": 11, "hotmail.com": 10}
DOMAIN_TYPOS = {
    "gmail.com": ["gmai.com", "gmial.com", "gmail.con", "gmaill.com"],
    "yahoo.com": ["yaho.com", "yahooo.com", "yahoo.co"],
    "rediffmail.com": ["rediffmai.com", "redifmail.com"],
    "outlook.com": ["outlok.com", "outlook.cm"],
    "hotmail.com": ["hotmial.com", "hotmail.co"],
}
LANDMARKS = ["Near City Hospital", "Opp. Bus Stand", "Behind Post Office", "Near Shiv Mandir", "Next to SBI ATM",
             "Near Railway Station", "Opp. Central Mall", "Near Gandhi Park"]

PHONE_WRONG = 0.05
EMAIL_TYPO = 0.03
DUPLICATE_PEOPLE = 0.03
NO_LINE_2 = 0.12
NO_PHONE = 0.08


@dataclass
class Shopper:
    id: int
    registered_at: datetime
    city: str
    device: str
    browser: str
    weight: float  # how often they shop, relative to others
    address_ids: list[int] = field(default_factory=list)
    has_wallet: bool = False
    last_seen: datetime | None = None
    is_active: bool = True


def valid_phone(rng: random.Random) -> str:
    return rng.choice("6789") + "".join(rng.choice("0123456789") for _ in range(9))


def wrong_phone(rng: random.Random, phone: str) -> str:
    """The same number written the ways real forms collect it."""
    return rng.choice([
        f"+91 {phone[:5]} {phone[5:]}", f"+91-{phone}", f"0{phone}", f"{phone[:5]}-{phone[5:]}",
        f"{phone}.0", phone[:9], phone + rng.choice("0123456789"), f"(+91) {phone[:3]} {phone[3:6]} {phone[6:]}",
    ])


def mixed_case(rng: random.Random, city: str) -> str:
    roll = rng.random()
    return city.lower() if roll < 0.15 else city.upper() if roll < 0.28 else city


def respell(rng: random.Random, name: str) -> str:
    """A slightly different spelling: doubled or dropped letter, swapped letters or lower case."""
    if len(name) < 4:
        return name + name[-1]
    i = rng.randrange(1, len(name) - 1)
    return rng.choice([
        name[:i] + name[i] + name[i:],  # Priya -> Priiya
        name[:i] + name[i + 1:],  # Sharma -> Sarma
        name[:i] + name[i + 1] + name[i] + name[i + 2:],  # Rahul -> Rhaul
        name.lower(),
        name + ("a" if not name.endswith("a") else "h"),  # Sharma -> Sharmah
    ])


def device_for(rng: random.Random) -> tuple[str, str]:
    device = rng.choices(["mobile", "desktop", "tablet"], weights=[62, 30, 8])[0]
    browsers = {
        "mobile": (["Chrome", "Safari", "Samsung Internet", "Firefox"], [68, 22, 7, 3]),
        "desktop": (["Chrome", "Edge", "Safari", "Firefox"], [64, 16, 10, 10]),
        "tablet": (["Safari", "Chrome"], [55, 45]),
    }[device]
    return device, rng.choices(*browsers)[0]


class People:
    def __init__(self, rng: random.Random, seed: int, password_hash: str):
        self.rng = rng
        self.fake = Faker("en_IN")
        self.fake.seed_instance(seed)
        self.password_hash = password_hash
        self.taken: set[str] = set()

    async def load_taken(self, session) -> None:
        self.taken = set(await session.scalars(select(User.email)))

    def _email(self, first: str, last: str) -> str:
        f, s = re.sub(r"[^a-z]", "", first.lower()) or "user", re.sub(r"[^a-z]", "", last.lower()) or "in"
        domain = self.rng.choices(list(DOMAINS), weights=list(DOMAINS.values()))[0]
        if self.rng.random() < EMAIL_TYPO:
            domain = self.rng.choice(DOMAIN_TYPOS[domain])
        for _ in range(50):
            local = self.rng.choice([f"{f}.{s}", f"{f}{s}", f"{f}_{s}", f"{f}.{s}{self.rng.randint(1, 99)}",
                                     f"{f[0]}{s}{self.rng.randint(10, 999)}", f"{f}{self.rng.randint(1980, 2006)}"])
            email = f"{local}@{domain}"
            if email not in self.taken:
                self.taken.add(email)
                return email
        email = f"{f}.{s}.{self.rng.getrandbits(32):x}@{domain}"
        self.taken.add(email)
        return email

    def _address_rows(
        self, user_id: int, name: str, phone: str | None, home: tuple, created: datetime, count: int, not_after: datetime
    ) -> list[dict]:
        rows = []
        for n in range(count):
            city, state, pin, _ = home if n == 0 else self.rng.choices(CITIES, weights=[c[3] for c in CITIES])[0]
            line_2 = None
            if self.rng.random() >= NO_LINE_2:
                line_2 = self.rng.choice([self.rng.choice(LANDMARKS), f"Flat {self.rng.randint(1, 15)}0{self.rng.randint(1, 8)}",
                                          self.fake.street_name()])
            at = created + timedelta(minutes=self.rng.uniform(2, 60 * 24 * 20) if n else self.rng.uniform(2, 30))
            if n and at >= not_after:  # a recent sign-up has not added its other addresses yet
                break
            rows.append({
                "user_id": user_id, "label": ["home", "work", "other"][min(n, 2)], "full_name": name,
                "phone": phone or valid_phone(self.rng), "address_line_1": self.fake.street_address(),
                "address_line_2": line_2, "city": mixed_case(self.rng, city), "state": state,
                "pincode": f"{pin}{self.rng.randint(0, 999):03d}", "country": "India", "is_default": n == 0,
                "is_active": True, "created_at": at, "updated_at": at,
            })
        return rows

    async def create(self, session, count: int, registration_times: list[datetime], not_after: datetime) -> list[Shopper]:
        """`count` shoppers plus about 3% duplicate sign-ups. The caller commits."""
        shoppers: list[Shopper] = []
        for registered in registration_times[:count]:
            first, last = self.fake.first_name(), self.fake.last_name()
            phone = None if self.rng.random() < NO_PHONE else valid_phone(self.rng)
            stored_phone = wrong_phone(self.rng, phone) if phone and self.rng.random() < PHONE_WRONG else phone
            home = self.rng.choices(CITIES, weights=[c[3] for c in CITIES])[0]
            people = [(first, last, registered)]
            if self.rng.random() < DUPLICATE_PEOPLE:  # signs up again later, spelled differently
                which = self.rng.random()
                again = (respell(self.rng, first), last) if which < 0.5 else (first, respell(self.rng, last))
                again_at = registered + timedelta(days=self.rng.uniform(3, 60))
                if again_at < not_after:  # never a sign-up in the future
                    people.append((*again, again_at))
            for f, surname, when in people:
                active = self.rng.random() > 0.01
                user_id = (await session.execute(insert(User).values(
                    email=self._email(f, surname), password_hash=self.password_hash, first_name=f, last_name=surname,
                    phone=stored_phone, role=UserRole.CUSTOMER, is_active=active,
                    is_verified=self.rng.random() < 0.75, created_at=when, updated_at=when,
                ))).inserted_primary_key[0]
                n_addresses = self.rng.choices([1, 2, 3], weights=[75, 20, 5])[0]
                rows = self._address_rows(user_id, f"{f} {surname}", stored_phone, home, when, n_addresses, not_after)
                address_ids = [(await session.execute(insert(Address).values(**row))).inserted_primary_key[0] for row in rows]
                device, browser = device_for(self.rng)
                shopper = Shopper(user_id, when, home[0], device, browser, self.rng.lognormvariate(0, 1), address_ids)
                if self.rng.random() < 0.25:
                    balance = Decimal(self.rng.randrange(500, 15000, 100))
                    await session.execute(insert(Wallet).values(user_id=user_id, balance=balance, created_at=when, updated_at=when))
                    shopper.has_wallet = True
                shopper.is_active = active
                shoppers.append(shopper)
        return shoppers
