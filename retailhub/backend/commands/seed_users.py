"""Create one dev account per role:  python -m commands.seed_users"""

import asyncio

from sqlalchemy import select

from app.config import settings
from app.database import SessionLocal, engine
from app.models import User, UserRole
from app.services.security import hash_password

ACCOUNTS = [
    ("admin@example.com", "Asha", "Admin", UserRole.ADMIN),
    ("seller@example.com", "Sameer", "Seller", UserRole.SELLER),
    ("customer@example.com", "Charu", "Customer", UserRole.CUSTOMER),
]


async def seed_users() -> None:
    if len(settings.seed_password) < 8:
        raise SystemExit("Set SEED_PASSWORD (8+ characters) in .env")
    async with SessionLocal() as session:
        for email, first, last, role in ACCOUNTS:
            if await session.scalar(select(User.id).where(User.email == email)):
                continue
            session.add(
                User(
                    email=email,
                    password_hash=hash_password(settings.seed_password),
                    first_name=first,
                    last_name=last,
                    role=role,
                    is_verified=True,
                )
            )
            print("created", email)
        await session.commit()


async def main() -> None:
    try:
        await seed_users()
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
